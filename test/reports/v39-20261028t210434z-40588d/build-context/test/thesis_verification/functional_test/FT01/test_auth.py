"""Thesis case FT01: actual assertions moved from test.backend.accounts.test_auth."""
from test.thesis_verification.shared.accounts.test_auth import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_auth import AuthenticationTests as _AuthenticationTestsFixture


class AuthenticationTests(_AuthenticationTestsFixture):
    def test_email_login_rotates_session_and_returns_only_safe_identity(self):
        session = self.client.session
        session['guest_marker'] = 'before-login'
        session.save()
        old_key = session.session_key
        old_token = self.csrf_token()
        response = self.client.post(
            '/api/auth/login/',
            {'email': ' Student@EXAMPLE.COM ', 'password': 'auth-test-password',
             'is_staff': True, 'role': 'admin'},
            format='json', HTTP_X_CSRFTOKEN=old_token,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['user'], {
            'id': self.student.pk, 'email': 'student@example.com', 'role': 'student',
        })
        self.assertNotEqual(old_key, self.client.session.session_key)
        self.assertFalse(Session.objects.filter(session_key=old_key).exists())
        self.assertEqual(self.client.session['guest_marker'], 'before-login')
        self.assertNotEqual(old_token, response.json()['csrfToken'])
        cookie = response.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(bool(cookie['secure']), settings.SESSION_COOKIE_SECURE)
        me = self.client.get('/api/auth/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json(), response.json()['user'])
        self.assertIn('no-store', me['Cache-Control'])
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_staff)
        self.assertIsNotNone(self.student.last_activity_at)
        self.assertIsNotNone(self.student.last_login)
        self.assertTrue(self.student.check_password('auth-test-password'))

    def test_logout_requires_post_and_current_csrf_then_invalidates_session(self):
        token_before_login = self.csrf_token()
        response = self.login()
        token = response.json()['csrfToken']
        old_key = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.student.refresh_from_db()
        activity = self.student.last_activity_at
        self.assertEqual(self.client.get('/api/auth/logout/').status_code, 405)
        self.assertEqual(self.client.post('/api/auth/logout/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(
            '/api/auth/logout/', {}, format='json', HTTP_X_CSRFTOKEN=token_before_login
        ).status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.last_activity_at, activity)
        response = self.client.post(
            '/api/auth/logout/', {}, format='json', HTTP_X_CSRFTOKEN=token
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(response.content)
        self.assertFalse(Session.objects.filter(session_key=old_key).exists())
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        replay = APIClient(enforce_csrf_checks=True)
        replay.cookies[settings.SESSION_COOKIE_NAME] = old_key
        self.assertEqual(replay.get('/api/auth/me/').status_code, 403)
        self.student.refresh_from_db()
        self.assertGreaterEqual(self.student.last_activity_at, activity)
