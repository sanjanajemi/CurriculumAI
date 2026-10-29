"""Thesis case FT06: actual assertions moved from test.backend.accounts.test_auth."""
from test.thesis_verification.shared.accounts.test_auth import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_auth import AuthenticationTests as _AuthenticationTestsFixture


class AuthenticationTests(_AuthenticationTestsFixture):
    def test_staff_uses_same_login_with_admin_role_and_no_internal_metadata(self):
        response = self.login(email='admin@example.com')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').json(), {
            'id': self.admin.pk, 'email': 'admin@example.com', 'role': 'admin',
        })
