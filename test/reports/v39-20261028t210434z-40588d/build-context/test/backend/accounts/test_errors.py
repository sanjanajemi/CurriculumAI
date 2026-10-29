"""Regression coverage for safe account failures with DEBUG enabled.

Synthetic exception details stand in for private database/password information;
the response and application warning must retain none of those details.
"""
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.test import APIClient

from accounts.account_management import CurrentPasswordInvalid
from config.middleware import ApiFailureResponseMiddleware
from accounts.middleware import AuthenticatedActivityMiddleware
from accounts.views import AccountUnavailable


@override_settings(DEBUG=True, CACHES={
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'account-error-tests'},
})
class AccountErrorTests(TestCase):
    """Ensure unexpected failures are controlled without changing expected validation."""
    @classmethod
    def setUpTestData(cls):
        """Create isolated accounts for login and permission-checked mutations."""
        User = get_user_model()
        cls.student = User.objects.create_user('error-student@example.com', 'test-only-password')
        cls.admin = User.objects.create_superuser('error-admin@example.com', 'test-only-password')

    def setUp(self):
        """Keep CSRF enabled and isolate rate-limit state from other test classes."""
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient(enforce_csrf_checks=True)

    def token(self):
        """Obtain the normal browser CSRF token."""
        return self.client.get('/api/auth/csrf/').json()['csrfToken']

    def assert_safe(self, response):
        """Require a fixed JSON 503 response without debug, password or SQL content."""
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'detail': AccountUnavailable.default_detail})
        self.assertNotIn('private-', response.content.decode())
        self.assertNotIn('test-only-password', response.content.decode())
        self.assertNotIn('Traceback', response.content.decode())
        self.assertIn('no-store', response['Cache-Control'])

    def test_unexpected_login_failure_is_safe(self):
        """Authentication/database exceptions cannot become DEBUG tracebacks."""
        for error in (RuntimeError('private-password'), DatabaseError('private-sql')):
            with patch('accounts.views.authenticate', side_effect=error), self.assertLogs('accounts.views') as logged:
                response = self.client.post('/api/auth/login/', {
                    'email': self.student.email, 'password': 'test-only-password',
                }, format='json', HTTP_X_CSRFTOKEN=self.token())
            self.assert_safe(response)
            self.assertNotIn('private-', ''.join(logged.output))

    def test_unexpected_account_deletion_failure_is_safe_and_preserves_user(self):
        """A failed deletion reports safely and does not remove student data."""
        self.client.force_login(self.student)
        with patch('accounts.account_views.account_management.delete_student_account',
                   side_effect=DatabaseError('private-connection-password')):
            response = self.client.delete('/api/auth/account/', {
                'confirm': True, 'current_password': 'test-only-password',
            }, format='json', HTTP_X_CSRFTOKEN=self.token())
        self.assert_safe(response)
        self.assertTrue(get_user_model().objects.filter(pk=self.student.pk).exists())

    def test_unexpected_admin_profile_failure_is_safe(self):
        """Administrator account views inherit the same exception safety boundary."""
        self.client.force_login(self.admin)
        with patch('accounts.account_views.account_management.update_admin_profile',
                   side_effect=RuntimeError('private-profile-details')):
            response = self.client.patch('/api/auth/admin/profile/', {'phone_number': '+4512345678'},
                                         format='json', HTTP_X_CSRFTOKEN=self.token())
        self.assert_safe(response)

    def test_unexpected_registration_and_password_reset_failures_are_safe(self):
        """Public registration/recovery endpoints do not leak internal mail/database errors."""
        for path, target in (
            ('register/request-code/', 'accounts.views.registration.request_code'),
            ('password-reset/request/', 'accounts.account_views.recovery.request_password_reset'),
        ):
            with patch(target, side_effect=RuntimeError('private-mail-credentials')):
                response = self.client.post('/api/auth/' + path, {'email': self.student.email},
                                            format='json', HTTP_X_CSRFTOKEN=self.token())
            self.assert_safe(response)

    def test_expected_login_and_account_validation_are_unchanged(self):
        """Bad credentials remain 401 and incorrect current passwords remain field errors."""
        response = self.client.post('/api/auth/login/', {'email': self.student.email, 'password': 'wrong'},
                                    format='json', HTTP_X_CSRFTOKEN=self.token())
        self.assertEqual((response.status_code, response.json()), (401, {'detail': 'Invalid email or password.'}))
        self.client.force_login(self.student)
        with patch('accounts.account_views.account_management.delete_student_account', side_effect=CurrentPasswordInvalid):
            response = self.client.delete('/api/auth/account/', {'confirm': True, 'current_password': 'wrong'},
                                          format='json', HTTP_X_CSRFTOKEN=self.token())
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'current_password': 'Current password is incorrect.'})

    def test_session_response_failure_is_redacted(self):
        """Failures outside DRF, such as session saving, are sanitized by the outer boundary."""
        self.client.force_login(self.student)
        self.client.raise_request_exception = False
        token = self.token()
        with patch('django.contrib.sessions.middleware.SessionMiddleware.process_response',
                   side_effect=RuntimeError('private-session-database')):
            response = self.client.post('/api/auth/logout/', {}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assert_safe(response)

    def test_activity_database_failure_does_not_replace_success(self):
        """Supplementary timestamp failure must not trigger retries of committed actions."""
        request = RequestFactory().get('/api/auth/me/')
        request.user = SimpleNamespace(is_authenticated=True, is_active=True, pk=self.student.pk)
        middleware = AuthenticatedActivityMiddleware(lambda request: HttpResponse(status=200))
        with patch('django.db.models.query.QuerySet.update', side_effect=DatabaseError('private-sql')):
            with self.assertLogs('accounts.middleware') as logged:
                response = middleware(request)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('private-', ''.join(logged.output))

    def test_outer_boundary_preserves_expected_response(self):
        """Controlled service errors and non-account responses are not rewritten."""
        for path, status in (('/api/auth/login/', 400), ('/api/auth/login/', 503), ('/other/', 500)):
            original = HttpResponse('expected', status=status)
            response = ApiFailureResponseMiddleware(lambda request: original)(RequestFactory().get(path))
            self.assertIs(response, original)
