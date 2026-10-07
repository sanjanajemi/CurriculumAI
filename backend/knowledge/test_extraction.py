"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
import io
from pathlib import Path
import socket
import ssl
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from docx import Document
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
import urllib3
from urllib3 import HTTPConnectionPool as RealHTTPConnectionPool

from .extraction import ExtractionError, extract_source
from .extraction import web
from .models import DocumentChunk, KnowledgeSource


def pdf_bytes(texts):
    """Build a small in-memory PDF fixture without relying on uploaded private material."""
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        if text:
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
            content = DecodedStreamObject()
            escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            content.set_data(f'BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET'.encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(content)
    writer.add_metadata({'/Title': 'PDF lecture'})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def pptx_bytes(empty=False):
    """Build an in-memory slide-deck fixture with known slide text/locations."""
    presentation = Presentation()
    presentation.core_properties.title = 'PPTX lecture'
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    if not empty:
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = '  Scala\nPattern matching  '
        group = slide.shapes.add_group_shape()
        group.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1)).text = 'Grouped text'
        table = slide.shapes.add_table(1, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
        table.cell(0, 0).text = 'val'
        table.cell(0, 1).text = 'var'
        presentation.slides.add_slide(presentation.slide_layouts[6])
        presentation.slides.add_slide(presentation.slide_layouts[6]).shapes.add_textbox(
            Inches(1), Inches(1), Inches(4), Inches(1)).text = 'Third slide'
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def docx_bytes(empty=False):
    """Build an in-memory Word fixture with known paragraph/table order."""
    document = Document()
    document.core_properties.title = 'DOCX lecture'
    if not empty:
        document.add_heading('Pattern matching', level=1)
        document.add_paragraph('  Match values.\nKeep raw whitespace.  ')
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = 'First cell'
        table.cell(0, 1).text = 'Second cell'
        nested = table.cell(0, 1).add_table(rows=1, cols=1)
        nested.cell(0, 0).text = 'Nested cell'
        document.add_paragraph('After table')
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def file_source(kind, data):
    """Register a file fixture in temporary test storage for extraction."""
    source = KnowledgeSource(title='Lecture', source_type=kind,
                             original_filename='lecture.' + kind.lower(), file='private/file')
    source.file.storage = Mock()
    source.file.storage.open.side_effect = lambda *args: io.BytesIO(data)
    return source


def response(body=b'<html><body><p>Scala notes</p></body></html>', status=200, headers=None):
    """Construct controlled SDK/HTTP response data for adapter validation."""
    return urllib3.HTTPResponse(body=io.BytesIO(body), status=status,
                               headers={'Content-Type': 'text/html; charset=utf-8'} if headers is None else headers,
                               preload_content=False)


def dns_answer(address='8.8.8.8'):
    """Construct a DNS-answer fixture to test destination validation without live
    resolution.
    """
    family = socket.AF_INET6 if ':' in address else socket.AF_INET
    sockaddr = (address, 443, 0, 0) if family == socket.AF_INET6 else (address, 443)
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', sockaddr)


class FileExtractionTests(SimpleTestCase):
    """Regression scenarios for File Extraction Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def assert_failure(self, source, code):
        """Assert the controlled operation fails with the expected safe category."""
        with self.assertRaises(ExtractionError) as caught:
            extract_source(source)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn('private/file', str(caught.exception))

    def test_pdf_raw_text_page_numbers_and_document_title(self):
        """Verify pdf raw text page numbers and document title."""
        source = file_source('PDF', pdf_bytes(['First page', '', '  Third page  ']))
        result = extract_source(source)
        self.assertEqual([segment.page_number for segment in result.segments], [1, 2, 3])
        self.assertEqual([segment.text for segment in result.segments], ['First page', '', '  Third page  '])
        self.assertEqual(result.metadata, {'page_count': 3, 'document_title': 'PDF lecture'})
        self.assertEqual(result.source_id, str(source.pk))
        self.assertEqual(result.title, 'Lecture')
        self.assertEqual(result.original_filename, 'lecture.pdf')
        self.assertTrue(all(segment.slide_number is None for segment in result.segments))
        self.assertEqual(result.segments[2].locator, 'Page 3')

    def test_pptx_slide_order_group_and_table_text(self):
        """Verify pptx slide order group and table text."""
        result = extract_source(file_source('PPTX', pptx_bytes()))
        self.assertEqual([segment.slide_number for segment in result.segments], [1, 2, 3])
        self.assertEqual(result.segments[0].text, '  Scala\nPattern matching  \nGrouped text\nval\tvar')
        self.assertEqual(result.segments[1].text, '')
        self.assertEqual(result.segments[2].text, 'Third slide')
        self.assertEqual(result.metadata['document_title'], 'PPTX lecture')
        self.assertEqual(result.segments[2].locator, 'Slide 3')

    def test_docx_order_headings_paragraphs_and_nested_tables(self):
        """Verify docx order headings paragraphs and nested tables."""
        result = extract_source(file_source('DOCX', docx_bytes()))
        self.assertEqual([segment.text for segment in result.segments], [
            'Pattern matching', '  Match values.\nKeep raw whitespace.  ',
            'First cell', 'Second cell', 'Nested cell', 'After table'])
        self.assertEqual(result.segments[0].metadata['heading_level'], 1)
        self.assertEqual(result.segments[-1].metadata['section_heading'], 'Pattern matching')
        self.assertIn('Row 1 / Cell 2', result.segments[4].locator)
        self.assertEqual(result.metadata['document_title'], 'DOCX lecture')

    def test_empty_documents_raise_controlled_error(self):
        """Verify empty documents raise controlled error."""
        for kind, data in [('PDF', pdf_bytes([''])), ('PPTX', pptx_bytes(True)), ('DOCX', docx_bytes(True))]:
            with self.subTest(kind=kind):
                self.assert_failure(file_source(kind, data), 'EMPTY_TEXT')

    def test_corrupt_documents_raise_controlled_error(self):
        """Verify corrupt documents raise controlled error."""
        for kind in ('PDF', 'PPTX', 'DOCX'):
            with self.subTest(kind=kind):
                self.assert_failure(file_source(kind, b'corrupt document'), 'UNREADABLE_DOCUMENT')

    def test_password_protected_pdf_has_specific_error(self):
        """Verify password protected pdf has specific error."""
        writer = PdfWriter(io.BytesIO(pdf_bytes(['Secret'])))
        writer.encrypt('test-only')
        output = io.BytesIO()
        writer.write(output)
        self.assert_failure(file_source('PDF', output.getvalue()), 'ENCRYPTED_DOCUMENT')

    def test_unsupported_source_rejected_before_storage(self):
        """Verify unsupported source rejected before storage."""
        source = file_source('XLSX', b'')
        self.assert_failure(source, 'UNSUPPORTED_SOURCE')
        source.file.storage.open.assert_not_called()

    def test_missing_or_unreadable_storage_has_safe_error(self):
        """Verify missing or unreadable storage has safe error."""
        self.assert_failure(KnowledgeSource(title='Missing', source_type='PDF'), 'UNREADABLE_DOCUMENT')
        source = file_source('PDF', b'')
        source.file.storage.open.side_effect = OSError('C:\\private\\secret.pdf')
        self.assert_failure(source, 'UNREADABLE_DOCUMENT')

    def test_output_limit_returns_no_partial_result(self):
        """Verify output limit returns no partial result."""
        with patch('knowledge.extraction.common.MAX_TEXT_CHARACTERS', 5):
            self.assert_failure(file_source('PDF', pdf_bytes(['abcdef'])), 'EXTRACTION_LIMIT')

    def test_office_expanded_package_size_limit(self):
        """Verify office expanded package size limit."""
        data = docx_bytes()
        with patch('knowledge.extraction.common.MAX_PACKAGE_BYTES', 10):
            self.assert_failure(file_source('DOCX', data), 'EXTRACTION_LIMIT')


class WebsiteExtractionTests(SimpleTestCase):
    """Regression scenarios for Website Extraction Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated WebsiteExtractionTests fixtures for repeatable regression
        checks.
        """
        self.dns = patch('knowledge.extraction.web.socket.getaddrinfo', return_value=[dns_answer()]).start()
        self.https_pool = patch('knowledge.extraction.web.urllib3.HTTPSConnectionPool').start()
        self.http_pool = patch('knowledge.extraction.web.urllib3.HTTPConnectionPool').start()
        self.addCleanup(patch.stopall)
        self.pool = self.https_pool.return_value
        self.pool.request.side_effect = lambda *args, **kwargs: response()
        self.http_pool.return_value.request.side_effect = lambda *args, **kwargs: response()

    def extract(self, url='https://course.example.org/scala'):
        """Exercise extraction with controlled fixture input and mocked acquisition."""
        return extract_source(KnowledgeSource(title='Website', source_type='WEBSITE', source_url=url))

    def assert_failure(self, code, url='https://course.example.org/scala'):
        """Assert the controlled operation fails with the expected safe category."""
        with self.assertRaises(ExtractionError) as caught:
            self.extract(url)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn('secret', str(caught.exception))

    def test_html_text_order_structure_and_page_metadata(self):
        """Verify html text order structure and page metadata."""
        body = b'''<html lang="en"><head><title>Scala page</title><style>secret CSS</style></head>
        <body><h1 id="matching">Pattern matching</h1><p>  Match <b>values</b>.<br>Next line.  </p>
        <script>secret script</script><div hidden>hidden secret</div><p aria-hidden="true">secret</p>
        <template>secret template</template><!-- secret comment --><pre>val x = 1\n  x</pre></body></html>'''
        self.pool.request.side_effect = lambda *a, **kw: response(body)
        result = self.extract()
        self.assertEqual([segment.text for segment in result.segments], [
            'Pattern matching', '  Match values.\nNext line.  ', 'val x = 1\n  x'])
        self.assertEqual(result.metadata['page_title'], 'Scala page')
        self.assertEqual(result.metadata['language'], 'en')
        self.assertEqual(result.metadata['original_url'], result.source_url)
        self.assertEqual(result.metadata['final_url'], result.source_url)
        self.assertEqual(result.segments[0].metadata['element_id'], 'matching')
        self.assertEqual(result.segments[1].metadata['section_heading'], 'Pattern matching')

    def test_pinned_ip_and_original_hostname_tls_validation(self):
        """Verify pinned ip and original hostname tls validation."""
        self.extract('https://course.example.org:443/scala?q=1#ignored')
        args, kwargs = self.https_pool.call_args
        self.assertEqual(args, ('8.8.8.8',))
        self.assertEqual(kwargs['server_hostname'], 'course.example.org')
        self.assertEqual(kwargs['assert_hostname'], 'course.example.org')
        self.assertEqual(kwargs['cert_reqs'], ssl.CERT_REQUIRED)
        self.assertEqual(kwargs['ssl_context'].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(kwargs['ssl_context'].check_hostname)
        self.assertEqual(kwargs['timeout'].connect_timeout, 5)
        self.assertEqual(kwargs['timeout'].read_timeout, 10)
        request_args, request_kwargs = self.pool.request.call_args
        self.assertEqual(request_args, ('GET', '/scala?q=1'))
        self.assertEqual(request_kwargs['headers']['Host'], 'course.example.org:443')
        for key in ('redirect', 'retries', 'preload_content', 'decode_content'):
            self.assertIs(request_kwargs[key], False)
        self.assertNotIn('Cookie', request_kwargs['headers'])
        self.pool.close.assert_called_once()

    def test_http_public_ip_literal_does_not_use_dns(self):
        """Verify http public ip literal does not use dns."""
        result = self.extract('http://8.8.8.8/notes')
        self.assertEqual(result.segments[0].text, 'Scala notes')
        self.dns.assert_not_called()
        self.http_pool.assert_called_once()

    def test_real_http_transport_uses_pinned_ip_and_original_host(self):
        """Verify real http transport uses pinned ip and original host."""
        wire_socket = Mock()
        body = b'<html><body><p>Actual HTTP parser</p></body></html>'
        wire_socket.makefile.return_value = io.BytesIO(
            b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: '
            + str(len(body)).encode('ascii') + b'\r\nConnection: close\r\n\r\n' + body)
        with patch.object(web.urllib3, 'HTTPConnectionPool', RealHTTPConnectionPool), \
                patch('urllib3.connection.connection.create_connection', return_value=wire_socket) as connect:
            result = self.extract('http://course.example.org/notes')
        self.assertEqual(result.segments[0].text, 'Actual HTTP parser')
        self.assertEqual(connect.call_args.args[0], ('8.8.8.8', 80))
        self.assertEqual(self.dns.call_count, 1)
        sent = b''.join(call.args[0] for call in wire_socket.sendall.call_args_list)
        self.assertIn(b'Host: course.example.org\r\n', sent)
        self.assertIn(b'GET /notes HTTP/1.1', sent)

    def test_idn_host_is_ascii_for_dns_and_tls(self):
        """Verify idn host is ascii for dns and tls."""
        self.extract('https://dansk-ø.example.org/scala')
        self.assertEqual(self.dns.call_args.args[0], 'xn--dansk--gya.example.org')
        self.assertEqual(self.https_pool.call_args.kwargs['server_hostname'], 'xn--dansk--gya.example.org')

    def test_unsafe_syntax_and_local_addresses_never_open_connection(self):
        """Verify unsafe syntax and local addresses never open connection."""
        for url in ('http://localhost/', 'http://127.0.0.1/', 'http://10.0.0.1/',
                    'https://[::1]/', 'http://169.254.169.254/', 'https://[fc00::1]/',
                    'https://[::ffff:127.0.0.1]/', 'http://0x7f000001/', 'http://127.1/',
                    'file:///secret', 'ftp://example.org/', 'http://user:secret@example.org/',
                    'http://db.internal/', 'http://example.org:8080/'):
            with self.subTest(url=url):
                self.assert_failure('UNSAFE_URL', url)
        self.https_pool.assert_not_called()
        self.http_pool.assert_not_called()

    def test_private_or_reserved_dns_answers_rejected(self):
        """Verify private or reserved dns answers rejected."""
        for address in ('127.0.0.1', '10.1.1.1', '169.254.169.254', '100.64.0.1',
                        '192.0.2.1', '224.0.0.1', '::1', 'fe80::1', 'fc00::1',
                        '::ffff:8.8.8.8', '64:ff9b::a00:1'):
            with self.subTest(address=address):
                self.dns.return_value = [dns_answer(address)]
                self.assert_failure('UNSAFE_URL')
        self.https_pool.assert_not_called()

    def test_mixed_public_private_dns_rejected_before_fetch(self):
        """Verify mixed public private dns rejected before fetch."""
        self.dns.return_value = [dns_answer(), dns_answer('192.168.1.1')]
        self.assert_failure('UNSAFE_URL')
        self.https_pool.assert_not_called()

    def test_public_ipv6_pinned_connection(self):
        """Verify public ipv6 pinned connection."""
        self.dns.return_value = [dns_answer('2606:4700:4700::1111')]
        self.extract()
        self.assertEqual(self.https_pool.call_args.args, ('2606:4700:4700::1111',))

    def test_safe_relative_redirect_revalidated_and_original_url_retained(self):
        """Verify safe relative redirect revalidated and original url retained."""
        self.pool.request.side_effect = [response(status=302, headers={'Location': '/new'}), response()]
        result = self.extract()
        self.assertEqual(result.metadata['final_url'], 'https://course.example.org/new')
        self.assertEqual(result.metadata['original_url'], 'https://course.example.org/scala')
        self.assertEqual(result.metadata['redirect_count'], 1)
        self.assertEqual(self.dns.call_count, 2)
        self.assertEqual(self.https_pool.call_count, 2)

    def test_unsafe_redirect_never_fetches_unsafe_destination(self):
        """Verify unsafe redirect never fetches unsafe destination."""
        for location in ('http://127.0.0.1/', 'https://10.0.0.1/', '//localhost/',
                         'file:///secret', 'https://user:secret@example.org/',
                         'https://[broken/',
                         'https://example.org/\nsecret', 'http://course.example.org/plain'):
            with self.subTest(location=location):
                self.pool.request.reset_mock()
                self.pool.request.side_effect = [response(status=302, headers={'Location': location})]
                self.assert_failure('UNSAFE_REDIRECT')
                self.assertEqual(self.pool.request.call_count, 1)

    def test_redirect_dns_rebinding_rejected_before_second_connection(self):
        """Verify redirect dns rebinding rejected before second connection."""
        self.dns.side_effect = [[dns_answer()], [dns_answer('10.0.0.1')]]
        self.pool.request.side_effect = [response(status=302, headers={'Location': '/redirect'})]
        self.assert_failure('UNSAFE_REDIRECT')
        self.assertEqual(self.https_pool.call_count, 1)

    def test_redirect_loop_limit(self):
        """Verify redirect loop limit."""
        self.pool.request.side_effect = lambda *a, **kw: response(status=302, headers={'Location': '/loop'})
        self.assert_failure('REDIRECT_LIMIT')
        self.assertEqual(self.pool.request.call_count, web.MAX_REDIRECTS + 1)

    def test_timeout_and_tls_connection_errors_have_safe_codes(self):
        """Verify timeout and tls connection errors have safe codes."""
        for error, code in [(urllib3.exceptions.ReadTimeoutError(None, '/secret', 'secret'), 'WEBSITE_TIMEOUT'),
                            (urllib3.exceptions.ConnectTimeoutError('secret'), 'WEBSITE_TIMEOUT'),
                            (urllib3.exceptions.SSLError('secret'), 'WEBSITE_FETCH_FAILED'),
                            (OSError('secret'), 'WEBSITE_FETCH_FAILED')]:
            with self.subTest(error=type(error).__name__):
                self.pool.request.side_effect = error
                self.assert_failure(code)
        self.assertEqual(self.pool.close.call_count, 4)

    def test_dns_error_and_empty_answers(self):
        """Verify dns error and empty answers."""
        self.dns.side_effect = socket.gaierror('secret')
        self.assert_failure('WEBSITE_FETCH_FAILED')
        self.dns.side_effect = None
        self.dns.return_value = []
        self.assert_failure('WEBSITE_FETCH_FAILED')
        self.https_pool.assert_not_called()

    def test_status_content_type_compression_and_bad_length_rejected(self):
        """Verify status content type compression and bad length rejected."""
        for status, headers in [(404, {'Content-Type': 'text/html'}),
                                (200, {'Content-Type': 'application/pdf'}),
                                (200, {'Content-Type': 'invalid-type'}),
                                (200, {}), (200, {'Content-Type': 'text/html', 'Content-Encoding': 'gzip'}),
                                (200, {'Content-Type': 'text/html', 'Content-Length': 'bad'}),
                                (302, {'Content-Type': 'text/html'})]:
            with self.subTest(status=status, headers=headers):
                self.pool.request.side_effect = lambda *a, **kw: response(status=status, headers=headers)
                self.assert_failure('INVALID_RESPONSE')

    def test_declared_and_streamed_response_limits(self):
        """Verify declared and streamed response limits."""
        with patch.object(web, 'MAX_RESPONSE_BYTES', 32):
            self.pool.request.side_effect = lambda *a, **kw: response(headers={
                'Content-Type': 'text/html', 'Content-Length': '33'})
            self.assert_failure('RESPONSE_TOO_LARGE')
            self.pool.request.side_effect = lambda *a, **kw: response(b'x' * 33)
            self.assert_failure('RESPONSE_TOO_LARGE')
            self.pool.request.side_effect = lambda *a, **kw: response(b'x' * 32, headers={'Content-Type': 'text/plain'})
            self.assertEqual(self.extract().segments[0].text, 'x' * 32)

    def test_read_failure_closes_response_and_connection(self):
        """Verify read failure closes response and connection."""
        broken = Mock(status=200, headers={'Content-Type': 'text/html'})
        broken.read.side_effect = urllib3.exceptions.ReadTimeoutError(None, '/secret', 'secret')
        self.pool.request.side_effect = None
        self.pool.request.return_value = broken
        self.assert_failure('WEBSITE_TIMEOUT')
        broken.close.assert_called_once()
        broken.release_conn.assert_called_once()
        self.pool.close.assert_called_once()

    def test_overall_deadline(self):
        """Verify overall deadline."""
        with patch.object(web, 'FETCH_DEADLINE_SECONDS', -1):
            self.assert_failure('WEBSITE_TIMEOUT')
        self.https_pool.assert_not_called()

    def test_empty_html_and_plain_text(self):
        """Verify empty html and plain text."""
        self.pool.request.side_effect = lambda *a, **kw: response(b'<html><script>secret</script><style>secret</style></html>')
        self.assert_failure('EMPTY_TEXT')
        self.pool.request.side_effect = lambda *a, **kw: response(b'  Scala\nval x = 1  ', headers={'Content-Type': 'text/plain'})
        self.assertEqual(self.extract().segments[0].text, '  Scala\nval x = 1  ')


class ExtractionPersistenceTests(TestCase):
    """Regression scenarios for Extraction Persistence Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated ExtractionPersistenceTests fixtures for repeatable regression
        checks.
        """
        root = Path(settings.BASE_DIR) / 'media'
        root.mkdir(exist_ok=True)
        self.temporary = TemporaryDirectory(prefix='phase8-tests-', dir=root)
        self.addCleanup(self.temporary.cleanup)
        override = override_settings(MEDIA_ROOT=self.temporary.name)
        override.enable()
        self.addCleanup(override.disable)

    def test_stored_source_extraction_does_not_change_status_or_create_chunks(self):
        """Verify stored source extraction does not change status or create chunks."""
        source = KnowledgeSource(title='Real stored PDF', source_type='PDF', original_filename='lecture.pdf')
        source.file.save('lecture.pdf', ContentFile(pdf_bytes(['Scala lecture'])), save=False)
        source.save()
        result = extract_source(source)
        self.assertEqual(result.segments[0].text, 'Scala lecture')
        source.refresh_from_db()
        self.assertEqual(source.status, 'QUEUED')
        self.assertEqual(source.current_stage, '')
        self.assertEqual(source.failed_stage, '')
        self.assertEqual(source.error_message, '')
        self.assertIsNone(source.processing_started_at)
        self.assertIsNone(source.processing_completed_at)
        self.assertEqual(source.metadata, {})
        self.assertEqual(DocumentChunk.objects.count(), 0)

    def test_failure_does_not_change_source_or_persist_partial_output(self):
        """Verify failure does not change source or persist partial output."""
        source = KnowledgeSource(title='Broken PDF', source_type='PDF')
        source.file.save('broken.pdf', ContentFile(b'corrupt PDF'), save=False)
        source.save()
        with self.assertRaises(ExtractionError):
            extract_source(source)
        source.refresh_from_db()
        self.assertEqual(source.status, 'QUEUED')
        self.assertEqual(source.error_message, '')
        self.assertEqual(DocumentChunk.objects.count(), 0)
