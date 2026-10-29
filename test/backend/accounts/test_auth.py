"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.accounts.test_auth import *  # noqa: F401,F403
from test.thesis_verification.shared.accounts.test_auth import AuthenticationTests as _AuthenticationTestsFixture


class AuthenticationTests(_AuthenticationTestsFixture):
    def test_wrong_password_unknown_email_and_disabled_account_share_failure(self):
        for email, password in (
            ('student@example.com', 'incorrect'),
            ('unknown@example.com', 'auth-test-password'),
            ('disabled@example.com', 'auth-test-password'),
        ):
            with self.subTest(email=email):
                response = self.login(email, password)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {'detail': 'Invalid email or password.'})
                self.assertNotIn('_auth_user_id', self.client.session)
        self.student.refresh_from_db()
        self.disabled.refresh_from_db()
        self.assertIsNone(self.student.last_activity_at)
        self.assertIsNone(self.disabled.last_activity_at)

    def test_email_and_password_required_without_username_fallback(self):
        token = self.csrf_token()
        for payload in (
            {'username': 'student@example.com', 'password': 'auth-test-password'},
            {'email': 'not-an-email', 'password': 'auth-test-password'},
            {'email': 'student@example.com'},
            {'email': 'student@example.com', 'password': ''},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    '/api/auth/login/', payload, format='json', HTTP_X_CSRFTOKEN=token
                )
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.login(password=' auth-test-password ').status_code, 401)

    def test_password_whitespace_is_preserved(self):
        self.student.set_password(' padded password ')
        self.student.save(update_fields=['password'])
        self.assertEqual(self.login(password=' padded password ').status_code, 200)

    def test_anonymous_and_basic_auth_cannot_access_private_endpoints(self):
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.assertEqual(self.client.post('/api/auth/logout/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.get(
            '/api/auth/me/',
            HTTP_AUTHORIZATION='Basic c3R1ZGVudEBleGFtcGxlLmNvbTphdXRoLXRlc3QtcGFzc3dvcmQ=',
        ).status_code, 403)

    def test_successful_authenticated_activity_updates_internal_timestamp_only(self):
        self.login()
        earlier = timezone.now() - timedelta(days=1)
        get_user_model().objects.filter(pk=self.student.pk).update(last_activity_at=earlier)
        self.assertEqual(self.client.post('/api/auth/me/', {}, format='json',
            HTTP_X_CSRFTOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value
        ).status_code, 405)
        self.student.refresh_from_db()
        self.assertEqual(self.student.last_activity_at, earlier)
        now = timezone.now()
        with patch('accounts.middleware.timezone.now', return_value=now):
            response = self.client.get('/api/auth/me/')
        self.assertEqual(set(response.json()), {'id', 'email', 'role'})
        self.student.refresh_from_db()
        self.assertEqual(self.student.last_activity_at, now)

    def test_disabled_user_loses_existing_session_access(self):
        self.login()
        get_user_model().objects.filter(pk=self.student.pk).update(is_active=False)
        self.student.refresh_from_db()
        activity = self.student.last_activity_at
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.last_activity_at, activity)

    def test_csrf_bootstrap_is_public_and_not_cached(self):
        response = self.client.get('/api/auth/csrf/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {'csrfToken'})
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.get('/api/auth/login/').status_code, 405)
        self.assertEqual(self.client.post('/api/auth/csrf/', {}, format='json').status_code, 405)
