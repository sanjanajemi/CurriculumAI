"""Regression tests for the accounts backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient


class AuthenticationTests(TestCase):
    """Regression scenarios for Authentication Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    @classmethod
    def setUpTestData(cls):
        """Prepare isolated AuthenticationTests fixtures for repeatable regression checks."""
        User = get_user_model()
        cls.student = User.objects.create_user('student@example.com', 'auth-test-password')
        cls.admin = User.objects.create_superuser('admin@example.com', 'auth-test-password')
        cls.disabled = User.objects.create_user(
            'disabled@example.com', 'auth-test-password', is_active=False
        )

    def setUp(self):
        """Prepare isolated AuthenticationTests fixtures for repeatable regression checks."""
        self.client = APIClient(enforce_csrf_checks=True)
        cache.clear()
        self.addCleanup(cache.clear)

    def csrf_token(self):
        """Obtain a real Django CSRF token for the test browser session."""
        response = self.client.get('/api/auth/csrf/')
        self.assertEqual(response.status_code, 200)
        return response.json()['csrfToken']

    def login(self, email='student@example.com', password='auth-test-password'):
        """Exercise email/password login with the fixture client and CSRF token."""
        return self.client.post(
            '/api/auth/login/', {'email': email, 'password': password},
            format='json', HTTP_X_CSRFTOKEN=self.csrf_token(),
        )

    def test_email_login_rotates_session_and_returns_only_safe_identity(self):
        """Verify email login rotates session and returns only safe identity."""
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

    def test_wrong_password_unknown_email_and_disabled_account_share_failure(self):
        """Verify wrong password unknown email and disabled account share failure."""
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

    def test_login_requires_csrf_even_for_anonymous_requests(self):
        """Verify login requires csrf even for anonymous requests."""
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

    def test_email_and_password_required_without_username_fallback(self):
        """Verify email and password required without username fallback."""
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
        """Verify password whitespace is preserved."""
        self.student.set_password(' padded password ')
        self.student.save(update_fields=['password'])
        self.assertEqual(self.login(password=' padded password ').status_code, 200)

    def test_anonymous_and_basic_auth_cannot_access_private_endpoints(self):
        """Verify anonymous and basic auth cannot access private endpoints."""
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.assertEqual(self.client.post('/api/auth/logout/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.get(
            '/api/auth/me/',
            HTTP_AUTHORIZATION='Basic c3R1ZGVudEBleGFtcGxlLmNvbTphdXRoLXRlc3QtcGFzc3dvcmQ=',
        ).status_code, 403)

    def test_logout_requires_post_and_current_csrf_then_invalidates_session(self):
        """Verify logout requires post and current csrf then invalidates session."""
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

    def test_successful_authenticated_activity_updates_internal_timestamp_only(self):
        """Verify successful authenticated activity updates internal timestamp only."""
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
        """Verify disabled user loses existing session access."""
        self.login()
        get_user_model().objects.filter(pk=self.student.pk).update(is_active=False)
        self.student.refresh_from_db()
        activity = self.student.last_activity_at
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.last_activity_at, activity)

    def test_staff_uses_same_login_with_admin_role_and_no_internal_metadata(self):
        """Verify staff uses same login with admin role and no internal metadata."""
        response = self.login(email='admin@example.com')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').json(), {
            'id': self.admin.pk, 'email': 'admin@example.com', 'role': 'admin',
        })

    def test_csrf_bootstrap_is_public_and_not_cached(self):
        """Verify csrf bootstrap is public and not cached."""
        response = self.client.get('/api/auth/csrf/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {'csrfToken'})
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(self.client.get('/api/auth/login/').status_code, 405)
        self.assertEqual(self.client.post('/api/auth/csrf/', {}, format='json').status_code, 405)
