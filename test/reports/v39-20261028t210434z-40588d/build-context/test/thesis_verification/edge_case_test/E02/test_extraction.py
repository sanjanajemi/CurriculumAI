"""Thesis case E02: actual assertions moved from test.backend.knowledge.test_extraction."""
from test.thesis_verification.shared.knowledge.test_extraction import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_extraction import WebsiteExtractionTests as _WebsiteExtractionTestsFixture


class WebsiteExtractionTests(_WebsiteExtractionTestsFixture):
    def test_unsafe_syntax_and_local_addresses_never_open_connection(self):
        for url in ('http://localhost/', 'http://127.0.0.1/', 'http://10.0.0.1/',
                    'https://[::1]/', 'http://169.254.169.254/', 'https://[fc00::1]/',
                    'https://[::ffff:127.0.0.1]/', 'http://0x7f000001/', 'http://127.1/',
                    'file:///secret', 'ftp://example.org/', 'http://user:secret@example.org/',
                    'http://db.internal/', 'http://example.org:8080/'):
            with self.subTest(url=url):
                self.assert_failure('UNSAFE_URL', url)
        self.https_pool.assert_not_called()
        self.http_pool.assert_not_called()

    def test_mixed_public_private_dns_rejected_before_fetch(self):
        self.dns.return_value = [dns_answer(), dns_answer('192.168.1.1')]
        self.assert_failure('UNSAFE_URL')
        self.https_pool.assert_not_called()

    def test_unsafe_redirect_never_fetches_unsafe_destination(self):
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
        self.dns.side_effect = [[dns_answer()], [dns_answer('10.0.0.1')]]
        self.pool.request.side_effect = [response(status=302, headers={'Location': '/redirect'})]
        self.assert_failure('UNSAFE_REDIRECT')
        self.assertEqual(self.https_pool.call_count, 1)
