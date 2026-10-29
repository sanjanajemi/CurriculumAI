"""Upload/URL registration checks; DNS resolution and network fetching belong to the
extraction layer.

Belongs to knowledge.
"""
import ipaddress
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .models import KnowledgeSource

EXTENSION_TYPES = {'.pdf': KnowledgeSource.SourceType.PDF,
                   '.pptx': KnowledgeSource.SourceType.PPTX,
                   '.docx': KnowledgeSource.SourceType.DOCX}


class InvalidSourceInput(Exception):
    """Field-specific source validation errors suitable for administrator responses."""
    def __init__(self, field, message):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.errors = {field: [message]}


def validate_title(title):
    """Require a bounded nonblank title without Unicode control characters and trim its
    outer whitespace.
    """
    if (not isinstance(title, str) or not title.strip() or len(title) > 255
            or any(unicodedata.category(c).startswith('C') for c in title)):
        raise InvalidSourceInput('title', 'Provide a nonempty title of at most 255 characters without control characters.')
    return title.strip()


def safe_filename(name):
    """Keep a sanitized basename and supported lowercase extension; this display name is
    separate from the UUID storage name.
    """
    if not isinstance(name, str):
        raise InvalidSourceInput('file', 'Provide a valid filename.')
    # Handles both Windows and POSIX paths; the actual storage name is a UUID.
    name = unicodedata.normalize('NFKC', name).replace('\\', '/').rsplit('/', 1)[-1]
    name = ''.join('_' if unicodedata.category(c).startswith('C') else c for c in name)
    name = re.sub(r'[<>:"|?*]', '_', name).strip().rstrip('. ')
    extension = PurePosixPath(name).suffix.lower()
    if extension not in EXTENSION_TYPES:
        raise InvalidSourceInput('file', 'Supported files are PDF (.pdf), PowerPoint (.pptx) and Word (.docx).')
    stem = name[:-len(extension)].strip(' .') or 'source'
    return stem[:255 - len(extension)] + extension


def validate_upload(upload):
    """Check upload size and format without extracting document text.

    Args:
        upload: Seekable Django file object exposing name and byte size.

    Returns:
        Tuple of sanitized display filename and KnowledgeSource source-type value.

    Raises:
        InvalidSourceInput: Empty/oversized file, unsupported extension or mismatched
            PDF signature/Office package entries.

    Content-Type is not trusted. These are registration checks, not full parser or
    malware validation; extraction enforces additional budgets. The stream is
    rewound after content inspection so hashing/storage can read from its start.
    """
    name = safe_filename(getattr(upload, 'name', None))
    if not isinstance(upload.size, int) or upload.size <= 0:
        raise InvalidSourceInput('file', 'The uploaded file must not be empty.')
    if upload.size > settings.KNOWLEDGE_MAX_FILE_BYTES:
        raise InvalidSourceInput('file', 'Maximum uploaded file size is 200 MB per file.')
    extension = PurePosixPath(name).suffix
    try:
        upload.seek(0)
        if extension == '.pdf':
            if not upload.read(8).startswith(b'%PDF-'):
                raise InvalidSourceInput('file', 'File content does not match PDF format.')
        else:
            # Check package entries only; never open/decompress XML or extract text.
            with zipfile.ZipFile(upload) as archive:
                parts = archive.namelist()
                expected = 'word/document.xml' if extension == '.docx' else 'ppt/presentation.xml'
                if len(parts) > 10_000 or '[Content_Types].xml' not in parts or expected not in parts:
                    raise InvalidSourceInput('file', 'File content does not match the selected Office format.')
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, EOFError):
        raise InvalidSourceInput('file', 'File content does not match the selected format.') from None
    finally:
        upload.seek(0)
    return name, EXTENSION_TYPES[extension]


def validate_website_url(value):
    """Reject malformed/non-HTTP(S), credential-bearing, alternate-port and obvious
    internal/local/numeric-obfuscated destinations.

    Returns the original URL or raises InvalidSourceInput with a safe source_url
    field error. No DNS lookup or HTTP request occurs here: extraction must also
    check resolved addresses and every redirect before opening sockets.
    """
    if (not isinstance(value, str) or len(value) > 2048
            or any(c.isspace() or unicodedata.category(c).startswith('C') for c in value)
            or '\\' in value):
        raise InvalidSourceInput('source_url', 'Provide a valid public HTTP or HTTPS URL.')
    try:
        URLValidator(schemes=['http', 'https'])(value)
        parsed = urlsplit(value)
        if parsed.scheme.lower() not in ('http', 'https') or parsed.username is not None or parsed.password is not None:
            raise ValueError
        if parsed.port not in (None, 80, 443):
            raise ValueError
        host = parsed.hostname.rstrip('.').encode('idna').decode('ascii').lower()
        if '%' in host:
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            # Reject single-label/internal names and alternate numeric IP spellings.
            suffixes = ('.localhost', '.local', '.internal', '.intranet', '.lan', '.corp',
                        '.home', '.home.arpa', '.test', '.invalid', '.example', '.onion')
            if ('.' not in host or host.endswith(suffixes)
                    or re.fullmatch(r'(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*', host)):
                raise ValueError
        else:
            # Includes private, loopback, link-local, shared, reserved and multicast.
            if not address.is_global or address.is_multicast:
                raise ValueError
            if address.version == 6 and (address.ipv4_mapped or address.sixtofour or address.teredo):
                raise ValueError
    except (ValidationError, ValueError, UnicodeError, AttributeError):
        raise InvalidSourceInput('source_url', 'Provide a valid public HTTP or HTTPS URL without credentials or an internal address.') from None
    return value
