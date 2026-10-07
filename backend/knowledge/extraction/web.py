"""Bounded public-page extraction with per-hop DNS validation, IP-pinned sockets and
verified TLS hostnames.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import ipaddress
import socket
import ssl
import time
from email.message import Message
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
import urllib3

from ..validation import InvalidSourceInput, validate_website_url
from .common import ExtractionError, SegmentCollector

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 10
FETCH_DEADLINE_SECONDS = 30
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
BLOCK_TAGS = {'p', 'li', 'pre', 'td', 'th', 'blockquote', 'div', 'section', 'article',
              'body', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}


def _public_address(value):
    """Reject nonpublic, reserved, multicast and address-transition destinations before a
    socket can be opened.
    """
    try:
        address = ipaddress.ip_address(value)
        if (not address.is_global or address.is_reserved or address.is_multicast
                or address.is_loopback or address.is_link_local or address.is_unspecified
                or '%' in value
                or address in ipaddress.ip_network('64:ff9b::/96')
                or (address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo))):
            raise ValueError
        return str(address)
    except ValueError:
        raise ExtractionError('UNSAFE_URL') from None


def _resolve_destination(url):
    """Validate URL structure and every DNS answer, reject mixed public/private results and
    choose one validated address for pinning.
    """
    try:
        validate_website_url(url)
    except InvalidSourceInput:
        raise ExtractionError('UNSAFE_URL') from None
    parsed = urlsplit(url)
    host = parsed.hostname.rstrip('.').encode('idna').decode('ascii').lower()
    port = parsed.port or (443 if parsed.scheme.lower() == 'https' else 80)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        try:
            answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM,
                                         proto=socket.IPPROTO_TCP)
        except (socket.gaierror, OSError):
            raise ExtractionError('WEBSITE_FETCH_FAILED') from None
        if not answers:
            raise ExtractionError('WEBSITE_FETCH_FAILED')
        # Reject mixed public/private DNS answers too, before opening any socket.
        addresses = [_public_address(answer[4][0]) for answer in answers]
    else:
        addresses = [_public_address(str(literal))]
    return parsed, host, port, addresses[0]


def _connection(parsed, host, port, address):
    """Connect to the validated IP while keeping the original Host/TLS hostname and normal
    certificate verification.
    """
    timeout = urllib3.Timeout(connect=CONNECT_TIMEOUT, read=READ_TIMEOUT)
    if parsed.scheme.lower() == 'https':
        return urllib3.HTTPSConnectionPool(
            address, port=port, timeout=timeout, retries=False,
            ssl_context=ssl.create_default_context(), cert_reqs=ssl.CERT_REQUIRED,
            server_hostname=host, assert_hostname=host,
        )
    return urllib3.HTTPConnectionPool(address, port=port, timeout=timeout, retries=False)


def _read_response(response, deadline):
    """Accept only bounded successful HTML/plain-text identity bodies, enforce
    length/stream/deadline limits and avoid decompression.
    """
    if response.status != 200:
        raise ExtractionError('INVALID_RESPONSE')
    raw_content_type = response.headers.get('Content-Type', '')
    if raw_content_type.split(';', 1)[0].strip().lower() not in (
            'text/html', 'application/xhtml+xml', 'text/plain'):
        raise ExtractionError('INVALID_RESPONSE')
    content_type = Message()
    content_type['content-type'] = raw_content_type
    # Ask for identity and refuse compressed bodies, bounding wire and parsed size alike.
    if response.headers.get('Content-Encoding', 'identity').lower().strip() not in ('', 'identity'):
        raise ExtractionError('INVALID_RESPONSE')
    length = response.headers.get('Content-Length')
    if length is not None:
        if len(length) > 20 or not length.isascii() or not length.isdecimal():
            raise ExtractionError('INVALID_RESPONSE')
        if int(length) > MAX_RESPONSE_BYTES:
            raise ExtractionError('RESPONSE_TOO_LARGE')
    data = bytearray()
    while True:
        if time.monotonic() > deadline:
            raise ExtractionError('WEBSITE_TIMEOUT')
        chunk = response.read(min(65_536, MAX_RESPONSE_BYTES + 1 - len(data)), decode_content=False)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > MAX_RESPONSE_BYTES:
            raise ExtractionError('RESPONSE_TOO_LARGE')
    if time.monotonic() > deadline:
        raise ExtractionError('WEBSITE_TIMEOUT')
    return bytes(data), content_type


def fetch_page(original_url):
    """No cookies, proxy environment, automatic retries, subrequests or redirects.
    
    Returns:
        Body bytes, parsed content type, final URL and redirect count.
    
    Raises:
        ExtractionError: Unsafe destinations/redirects, size, response or timeout
        failures.
    
    Security:
        Every hop is resolved and validated, then connected by validated IP. Host
        and
        TLS hostname remain original. The deadline is checked between operations;
        DNS/socket timing can exceed it before the next check. No database writes.
    """
    current_url = original_url
    deadline = time.monotonic() + FETCH_DEADLINE_SECONDS
    for redirect_count in range(MAX_REDIRECTS + 1):
        if time.monotonic() > deadline:
            raise ExtractionError('WEBSITE_TIMEOUT')
        try:
            parsed, host, port, address = _resolve_destination(current_url)
        except ExtractionError as error:
            if redirect_count and error.code == 'UNSAFE_URL':
                raise ExtractionError('UNSAFE_REDIRECT') from None
            raise
        pool = None
        response = None
        try:
            if time.monotonic() > deadline:
                raise ExtractionError('WEBSITE_TIMEOUT')
            # Connect to the already checked IP rather than resolving the hostname
            # again: otherwise DNS rebinding could swap in an internal destination.
            pool = _connection(parsed, host, port, address)
            host_header = f'[{host}]' if ':' in host else host
            if parsed.port is not None:
                host_header += f':{port}'
            target = quote(parsed.path or '/', safe="/%:@!$&'()*+,;=-._~")
            if parsed.query:
                target += '?' + quote(parsed.query, safe="/%?:@!$&'()*+,;=-._~")
            response = pool.request(
                'GET', target, headers={'Host': host_header, 'Accept-Encoding': 'identity',
                                        'User-Agent': 'CurriculumAI-SourceExtractor/1.0',
                                        'Accept': 'text/html, application/xhtml+xml, text/plain'},
                redirect=False, retries=False, preload_content=False, decode_content=False,
                assert_same_host=False,
            )
            if response.status in REDIRECT_STATUSES:
                if redirect_count == MAX_REDIRECTS:
                    raise ExtractionError('REDIRECT_LIMIT')
                location = response.headers.get('Location')
                if not location:
                    raise ExtractionError('INVALID_RESPONSE')
                # Validate before urljoin can discard a control character in Location.
                if any(ord(c) < 32 or c.isspace() for c in location) or '\\' in location:
                    raise ExtractionError('UNSAFE_REDIRECT')
                try:
                    next_url = urljoin(current_url, location)
                    if parsed.scheme.lower() == 'https' and urlsplit(next_url).scheme.lower() == 'http':
                        raise ExtractionError('UNSAFE_REDIRECT')
                except ValueError:
                    raise ExtractionError('UNSAFE_REDIRECT') from None
                current_url = next_url
                continue
            data, content_type = _read_response(response, deadline)
            return data, content_type, current_url, redirect_count
        except (urllib3.exceptions.TimeoutError, TimeoutError):
            raise ExtractionError('WEBSITE_TIMEOUT') from None
        except (urllib3.exceptions.HTTPError, OSError, ValueError):
            raise ExtractionError('WEBSITE_FETCH_FAILED') from None
        finally:
            # Do not drain untrusted/oversized responses or reuse a connection across hops.
            if response is not None:
                response.close()
                response.release_conn()
            if pool is not None:
                pool.close()


def _html_segments(data, encoding):
    """Remove scripts/styles/hidden nodes and collect readable document-order blocks with
    section and element metadata.
    """
    soup = BeautifulSoup(data, 'html.parser', from_encoding=encoding)
    title = soup.title.get_text() if soup.title else ''
    language = soup.html.get('lang', '') if soup.html else ''
    for element in soup.find_all(['head', 'script', 'style', 'template', 'noscript']):
        element.decompose()
    for element in soup.find_all(attrs={'hidden': True}) + soup.find_all(attrs={'aria-hidden': 'true'}):
        if element.parent is not None:
            element.decompose()
    root = soup.body or soup
    output = SegmentCollector()
    current = None
    pieces = []
    section_heading = ''

    def flush():
        """Commit the current text block, update its heading context and attach useful
        location metadata without normalizing source text.
        """
        nonlocal section_heading
        text = ''.join(pieces)
        if not text.strip():
            return
        tag_name = current.name if isinstance(current, Tag) else 'text'
        heading = int(tag_name[1]) if tag_name in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'} else None
        if heading:
            section_heading = text
        metadata = {'kind': tag_name, 'heading_level': heading, 'section_heading': section_heading}
        if isinstance(current, Tag) and current.get('id'):
            metadata['element_id'] = current['id']
        output.add(text, locator=f'Block {len(output.segments) + 1}', metadata=metadata)

    for node in root.descendants:
        if isinstance(node, Comment):
            continue
        if isinstance(node, NavigableString) or (isinstance(node, Tag) and node.name == 'br'):
            block = next((ancestor for ancestor in node.parents if ancestor.name in BLOCK_TAGS), root)
            if block is not current:
                flush()
                pieces = []
                current = block
            pieces.append('\n' if isinstance(node, Tag) else str(node))
    flush()
    return output.finish(), {'page_title': title, 'language': language,
                             'encoding': soup.original_encoding or encoding or ''}


def extract_website(url):
    """Fetch one safe bounded page and parse HTML/plain text into raw segments with
    original/final URL metadata.
    """
    data, content_type, final_url, redirect_count = fetch_page(url)
    encoding = content_type.get_content_charset()
    if content_type.get_content_type() == 'text/plain':
        try:
            text = data.decode(encoding or 'utf-8')
        except (UnicodeError, LookupError):
            raise ExtractionError('INVALID_RESPONSE') from None
        output = SegmentCollector()
        output.add(text, locator='Page', metadata={'kind': 'text'})
        segments, metadata = output.finish(), {'page_title': '', 'encoding': encoding or 'utf-8'}
    else:
        segments, metadata = _html_segments(data, encoding)
    metadata.update({'original_url': url, 'final_url': final_url, 'redirect_count': redirect_count})
    return segments, metadata
