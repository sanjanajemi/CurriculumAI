"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.knowledge.test_extraction import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_extraction import FileExtractionTests as _FileExtractionTestsFixture
from test.thesis_verification.shared.knowledge.test_extraction import WebsiteExtractionTests as _WebsiteExtractionTestsFixture
from test.thesis_verification.shared.knowledge.test_extraction import ExtractionPersistenceTests as _ExtractionPersistenceTestsFixture


class FileExtractionTests(_FileExtractionTestsFixture):
    def test_empty_documents_raise_controlled_error(self):
        for kind, data in [('PDF', pdf_bytes([''])), ('PPTX', pptx_bytes(True)), ('DOCX', docx_bytes(True))]:
            with self.subTest(kind=kind):
                self.assert_failure(file_source(kind, data), 'EMPTY_TEXT')

    def test_corrupt_documents_raise_controlled_error(self):
        for kind in ('PDF', 'PPTX', 'DOCX'):
            with self.subTest(kind=kind):
                self.assert_failure(file_source(kind, b'corrupt document'), 'UNREADABLE_DOCUMENT')

    def test_password_protected_pdf_has_specific_error(self):
        writer = PdfWriter(io.BytesIO(pdf_bytes(['Secret'])))
        writer.encrypt('test-only')
        output = io.BytesIO()
        writer.write(output)
        self.assert_failure(file_source('PDF', output.getvalue()), 'ENCRYPTED_DOCUMENT')

    def test_unsupported_source_rejected_before_storage(self):
        source = file_source('XLSX', b'')
        self.assert_failure(source, 'UNSUPPORTED_SOURCE')
        source.file.storage.open.assert_not_called()

    def test_missing_or_unreadable_storage_has_safe_error(self):
        self.assert_failure(KnowledgeSource(title='Missing', source_type='PDF'), 'UNREADABLE_DOCUMENT')
        source = file_source('PDF', b'')
        source.file.storage.open.side_effect = OSError('C:\\private\\secret.pdf')
        self.assert_failure(source, 'UNREADABLE_DOCUMENT')

    def test_output_limit_returns_no_partial_result(self):
        with patch('knowledge.extraction.common.MAX_TEXT_CHARACTERS', 5):
            self.assert_failure(file_source('PDF', pdf_bytes(['abcdef'])), 'EXTRACTION_LIMIT')

    def test_office_expanded_package_size_limit(self):
        data = docx_bytes()
        with patch('knowledge.extraction.common.MAX_PACKAGE_BYTES', 10):
            self.assert_failure(file_source('DOCX', data), 'EXTRACTION_LIMIT')


class WebsiteExtractionTests(_WebsiteExtractionTestsFixture):
    def test_html_text_order_structure_and_page_metadata(self):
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
        result = self.extract('http://8.8.8.8/notes')
        self.assertEqual(result.segments[0].text, 'Scala notes')
        self.dns.assert_not_called()
        self.http_pool.assert_called_once()

    def test_real_http_transport_uses_pinned_ip_and_original_host(self):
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
        self.extract('https://dansk-ø.example.org/scala')
        self.assertEqual(self.dns.call_args.args[0], 'xn--dansk--gya.example.org')
        self.assertEqual(self.https_pool.call_args.kwargs['server_hostname'], 'xn--dansk--gya.example.org')

    def test_private_or_reserved_dns_answers_rejected(self):
        for address in ('127.0.0.1', '10.1.1.1', '169.254.169.254', '100.64.0.1',
                        '192.0.2.1', '224.0.0.1', '::1', 'fe80::1', 'fc00::1',
                        '::ffff:8.8.8.8', '64:ff9b::a00:1'):
            with self.subTest(address=address):
                self.dns.return_value = [dns_answer(address)]
                self.assert_failure('UNSAFE_URL')
        self.https_pool.assert_not_called()

    def test_public_ipv6_pinned_connection(self):
        self.dns.return_value = [dns_answer('2606:4700:4700::1111')]
        self.extract()
        self.assertEqual(self.https_pool.call_args.args, ('2606:4700:4700::1111',))

    def test_safe_relative_redirect_revalidated_and_original_url_retained(self):
        self.pool.request.side_effect = [response(status=302, headers={'Location': '/new'}), response()]
        result = self.extract()
        self.assertEqual(result.metadata['final_url'], 'https://course.example.org/new')
        self.assertEqual(result.metadata['original_url'], 'https://course.example.org/scala')
        self.assertEqual(result.metadata['redirect_count'], 1)
        self.assertEqual(self.dns.call_count, 2)
        self.assertEqual(self.https_pool.call_count, 2)

    def test_redirect_loop_limit(self):
        self.pool.request.side_effect = lambda *a, **kw: response(status=302, headers={'Location': '/loop'})
        self.assert_failure('REDIRECT_LIMIT')
        self.assertEqual(self.pool.request.call_count, web.MAX_REDIRECTS + 1)

    def test_timeout_and_tls_connection_errors_have_safe_codes(self):
        for error, code in [(urllib3.exceptions.ReadTimeoutError(None, '/secret', 'secret'), 'WEBSITE_TIMEOUT'),
                            (urllib3.exceptions.ConnectTimeoutError('secret'), 'WEBSITE_TIMEOUT'),
                            (urllib3.exceptions.SSLError('secret'), 'WEBSITE_FETCH_FAILED'),
                            (OSError('secret'), 'WEBSITE_FETCH_FAILED')]:
            with self.subTest(error=type(error).__name__):
                self.pool.request.side_effect = error
                self.assert_failure(code)
        self.assertEqual(self.pool.close.call_count, 4)

    def test_dns_error_and_empty_answers(self):
        self.dns.side_effect = socket.gaierror('secret')
        self.assert_failure('WEBSITE_FETCH_FAILED')
        self.dns.side_effect = None
        self.dns.return_value = []
        self.assert_failure('WEBSITE_FETCH_FAILED')
        self.https_pool.assert_not_called()

    def test_status_content_type_compression_and_bad_length_rejected(self):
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
        with patch.object(web, 'MAX_RESPONSE_BYTES', 32):
            self.pool.request.side_effect = lambda *a, **kw: response(headers={
                'Content-Type': 'text/html', 'Content-Length': '33'})
            self.assert_failure('RESPONSE_TOO_LARGE')
            self.pool.request.side_effect = lambda *a, **kw: response(b'x' * 33)
            self.assert_failure('RESPONSE_TOO_LARGE')
            self.pool.request.side_effect = lambda *a, **kw: response(b'x' * 32, headers={'Content-Type': 'text/plain'})
            self.assertEqual(self.extract().segments[0].text, 'x' * 32)

    def test_read_failure_closes_response_and_connection(self):
        broken = Mock(status=200, headers={'Content-Type': 'text/html'})
        broken.read.side_effect = urllib3.exceptions.ReadTimeoutError(None, '/secret', 'secret')
        self.pool.request.side_effect = None
        self.pool.request.return_value = broken
        self.assert_failure('WEBSITE_TIMEOUT')
        broken.close.assert_called_once()
        broken.release_conn.assert_called_once()
        self.pool.close.assert_called_once()

    def test_overall_deadline(self):
        with patch.object(web, 'FETCH_DEADLINE_SECONDS', -1):
            self.assert_failure('WEBSITE_TIMEOUT')
        self.https_pool.assert_not_called()

    def test_empty_html_and_plain_text(self):
        self.pool.request.side_effect = lambda *a, **kw: response(b'<html><script>secret</script><style>secret</style></html>')
        self.assert_failure('EMPTY_TEXT')
        self.pool.request.side_effect = lambda *a, **kw: response(b'  Scala\nval x = 1  ', headers={'Content-Type': 'text/plain'})
        self.assertEqual(self.extract().segments[0].text, '  Scala\nval x = 1  ')


class ExtractionPersistenceTests(_ExtractionPersistenceTestsFixture):
    def test_stored_source_extraction_does_not_change_status_or_create_chunks(self):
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
        source = KnowledgeSource(title='Broken PDF', source_type='PDF')
        source.file.save('broken.pdf', ContentFile(b'corrupt PDF'), save=False)
        source.save()
        with self.assertRaises(ExtractionError):
            extract_source(source)
        source.refresh_from_db()
        self.assertEqual(source.status, 'QUEUED')
        self.assertEqual(source.error_message, '')
        self.assertEqual(DocumentChunk.objects.count(), 0)
