"""Thesis case FT01: actual assertions moved from test.backend.accounts.test_registration."""
from test.thesis_verification.shared.accounts.test_registration import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_registration import RegistrationTests as _RegistrationTestsFixture


class RegistrationTests(_RegistrationTestsFixture):
    def test_full_flow_creates_student_only_after_verification_and_logs_in(self):
        """Account completion authenticates immediately without a second login request."""
        self.request_code(' New.Student@EXAMPLE.COM ')
        self.assertFalse(get_user_model().objects.exists())
        self.verify()
        self.assertFalse(get_user_model().objects.exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        response = self.complete(is_staff=True, is_superuser=True, role='admin')
        self.assertEqual(response.status_code, 201)
        user = get_user_model().objects.get(email=self.email)
        self.assertTrue(user.check_password(self.password))
        self.assertNotEqual(user.password, self.password)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.last_activity_at)
        self.assertIsNotNone(user.last_login)
        self.assertEqual(response.json()['user'], {
            'id': user.pk, 'email': self.email, 'role': 'student',
        })
        self.assertNotIn(self.password, response.content.decode())
        self.assertIn('no-store', response['Cache-Control'])
        self.assertFalse(PendingEmailVerification.objects.exists())
        self.assertNotIn(REGISTRATION_SESSION_KEY, self.client.session)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        self.assertEqual(set(response.json()), {'user', 'detail', 'csrfToken'})
        self.assertEqual(self.client.get('/api/auth/me/').json(), response.json()['user'])
