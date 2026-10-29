"""Thesis case E07: actual assertions moved from test.backend.accounts.test_auth."""
from test.thesis_verification.shared.accounts.test_auth import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_auth import AuthenticationTests as _AuthenticationTestsFixture


class AuthenticationTests(_AuthenticationTestsFixture):
    #Final — Chapter 5 §5.7: anonymous login still requires CSRF proof
    def test_login_requires_csrf_even_for_anonymous_requests(self):
        data = {'email': 'student@example.com', 'password': 'auth-test-password'}
        response = self.client.post('/api/auth/login/', data, format='json')
        self.assertEqual(response.status_code, 403)
        token = self.csrf_token()
        response = self.client.post(
            '/api/auth/login/', data, format='json', HTTP_X_CSRFTOKEN='bad-token'
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            '/api/auth/login/', data, format='json', HTTP_X_CSRFTOKEN=token,
            HTTP_ORIGIN='https://untrusted.example',
        )
        self.assertEqual(response.status_code, 403)
        self.student.refresh_from_db()
        self.assertIsNone(self.student.last_activity_at)
