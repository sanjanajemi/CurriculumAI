"""Isolated regressions for disabled Django admin and safe API infrastructure errors.

Synthetic failures never call AI or read real conversations. Terminal administrator
creation is checked on Django's test database rather than the application database.
"""
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.http import Http404, HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import Resolver404, resolve

from accounts.views import AccountUnavailable
from qa.fallback.common import FRIENDLY_ERROR
from config.middleware import ApiFailureResponseMiddleware


@override_settings(DEBUG=True, ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class ApiInfrastructureBoundaryTests(SimpleTestCase):
    """Keep debug failures out of every API family without rewriting expected errors."""
    paths = ('/api/auth/csrf/', '/api/qa/answer/', '/api/chat/conversations/',
             '/api/knowledge/sources/', '/api/schema/', '/api/docs/')

    def assert_safe(self, response, path):
        """Require fixed, non-cacheable JSON without synthetic private exception data."""
        self.assertEqual(response.status_code, 503)
        detail = (AccountUnavailable.default_detail if path.startswith('/api/auth/')
                  else FRIENDLY_ERROR if path.startswith('/api/qa/')
                  else 'An unexpected error occurred. Please try again shortly.')
        self.assertEqual(response.json(), {'detail': detail})
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertIn('no-store', response['Cache-Control'])
        for marker in ('synthetic-private-infrastructure', 'Traceback', '<html', 'RuntimeError'):
            self.assertNotIn(marker, response.content.decode())

    def test_request_and_response_middleware_failures_are_safe_across_api_families(self):
        """Django-converted failures outside DRF cannot disclose debug HTML."""
        self.client.raise_request_exception = False
        for method in ('process_request', 'process_response'):
            for path in self.paths:
                with self.subTest(method=method, path=path), patch(
                    'django.contrib.sessions.middleware.SessionMiddleware.' + method,
                    side_effect=RuntimeError('synthetic-private-infrastructure'),
                ):
                    self.assert_safe(self.client.get(path), path)

    def test_outer_security_middleware_failure_is_also_redacted(self):
        """The boundary wraps even middleware formerly located outside it."""
        self.client.raise_request_exception = False
        with patch('django.middleware.security.SecurityMiddleware.process_request',
                   side_effect=RuntimeError('synthetic-private-infrastructure')):
            self.assert_safe(self.client.get('/api/chat/conversations/'), '/api/chat/conversations/')

    def test_direct_unexpected_exception_logs_class_without_private_value(self):
        """Propagating exceptions remain diagnosable without logging request/exception values."""
        def fail(request):
            """Simulate a failing infrastructure callback; no domain service is invoked."""
            raise RuntimeError('synthetic-private-infrastructure')
        request = RequestFactory().get('/api/knowledge/sources/')
        with self.assertLogs('config.middleware', level='ERROR') as captured:
            response = ApiFailureResponseMiddleware(fail)(request)
        self.assertEqual(response.status_code, 503)
        self.assertIn('RuntimeError', ''.join(captured.output))
        self.assertNotIn('synthetic-private-infrastructure', ''.join(captured.output))

    def test_expected_statuses_and_non_api_errors_are_preserved(self):
        """Validation, permission, missing-object and controlled service errors retain shape."""
        for status in (200, 400, 401, 403, 404, 405, 409, 429, 503):
            original = HttpResponse('expected', status=status)
            response = ApiFailureResponseMiddleware(lambda request: original)(
                RequestFactory().get('/api/knowledge/sources/'))
            self.assertIs(response, original)
        original = HttpResponse('outside API', status=500)
        self.assertIs(ApiFailureResponseMiddleware(lambda request: original)(
            RequestFactory().get('/other/')), original)
        with self.assertRaises(Http404):
            ApiFailureResponseMiddleware(lambda request: (_ for _ in ()).throw(Http404()))(
                RequestFactory().get('/api/missing/'))

    def test_redaction_retains_existing_cors_and_security_headers(self):
        """Moving the boundary outward must not break credentialed error transport."""
        original = HttpResponse('synthetic-private-infrastructure', status=500)
        original['Access-Control-Allow-Origin'] = 'http://localhost:5173'
        original['Access-Control-Allow-Credentials'] = 'true'
        original['Vary'] = 'Origin'
        original['X-Content-Type-Options'] = 'nosniff'
        response = ApiFailureResponseMiddleware(lambda request: original)(
            RequestFactory().get('/api/chat/conversations/'))
        for name in ('Access-Control-Allow-Origin', 'Access-Control-Allow-Credentials',
                     'Vary', 'X-Content-Type-Options'):
            self.assertEqual(response[name], original[name])
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertNotIn('synthetic-private-infrastructure', response.content.decode())


class DisabledDjangoAdminTests(SimpleTestCase):
    """The unused backend portal must not expose an alternate authentication path."""
    def test_builtin_admin_get_and_post_are_not_registered(self):
        """Both entry paths and submission paths return 404 without an admin login form."""
        for path in ('/admin/', '/admin/login/'):
            with self.assertRaises(Resolver404):
                resolve(path)
            for method in ('get', 'post'):
                response = getattr(self.client, method)(path)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn('id_password', response.content.decode())

    def test_custom_administrator_api_routes_remain_registered(self):
        """Only Django's portal is disabled; product administration remains available."""
        for path in ('/api/auth/login/', '/api/auth/admin/profile/', '/api/auth/admin/users/',
                     '/api/knowledge/sources/'):
            self.assertIsNotNone(resolve(path).func)


class AdministratorCommandTests(TestCase):
    """Management commands retain administrator creation on the isolated test database."""
    def test_createsuperuser_still_creates_hashed_application_administrator(self):
        """Removing HTTP routes does not change Django user creation or database-role flags."""
        with patch.dict('os.environ', {'DJANGO_SUPERUSER_PASSWORD': 'Synthetic-Command!Only-86'}):
            call_command('createsuperuser', email='command-admin@example.com', interactive=False,
                         stdout=StringIO(), stderr=StringIO())
        user = get_user_model().objects.get(email='command-admin@example.com')
        self.assertTrue(user.is_staff and user.is_superuser)
        self.assertTrue(user.check_password('Synthetic-Command!Only-86'))
        self.assertNotEqual(user.password, 'Synthetic-Command!Only-86')
