"""Configuration and browser-origin regression tests without deployment side effects.

Settings are loaded into a separate module with synthetic environment values;
the application's real .env, database and SMTP/OpenAI services are never used.
"""
import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from config.environment import (boolean_env, integer_env, list_env, login_rate_env,
                          origins_env, proxy_ssl_header_env)


class EnvironmentConfigurationTests(SimpleTestCase):
    """Exercise development/production settings and reject malformed trust inputs."""
    def load(self, **overrides):
        """Evaluate settings independently using test-only secrets and no local dotenv file."""
        environment = {
            'DJANGO_SECRET_KEY': 'configuration-test-placeholder',
            'CHAT_ENCRYPTION_KEY': Fernet.generate_key().decode(),
            'DB_NAME': 'configuration_test', 'DB_USER': 'test_role', 'DB_PASSWORD': 'test-only',
            'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'DEFAULT_FROM_EMAIL': 'test@example.com', 'EMAIL_HOST': 'smtp.example.com',
            'PASSWORD_RESET_CONFIRM_URL': 'https://example.com/reset/',
        }
        environment.update(overrides)
        path = Path(settings.BASE_DIR) / 'config' / 'settings.py'
        spec = importlib.util.spec_from_file_location('config.configuration_under_test', path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, environment, clear=True), patch('dotenv.load_dotenv'):
            spec.loader.exec_module(module)
        return module

    def test_local_defaults_do_not_force_https(self):
        """DEBUG development supports HTTP and only the exact localhost Vite origin."""
        local = self.load(DJANGO_DEBUG='True')
        self.assertTrue(local.DEBUG)
        self.assertFalse(local.SECURE_SSL_REDIRECT)
        self.assertFalse(local.SESSION_COOKIE_SECURE)
        self.assertFalse(local.CSRF_COOKIE_SECURE)
        self.assertEqual(local.ALLOWED_HOSTS, ['localhost', '127.0.0.1'])
        self.assertEqual(local.CORS_ALLOWED_ORIGINS, ['http://localhost:5173'])
        self.assertEqual(local.CSRF_TRUSTED_ORIGINS, ['http://localhost:5173'])
        self.assertFalse(local.CORS_ALLOW_ALL_ORIGINS)
        self.assertTrue(local.CORS_ALLOW_CREDENTIALS)

    def test_production_defaults_require_https_and_trust_no_proxy(self):
        """Production has secure cookies/redirects and no implicit browser/proxy trust."""
        deployed = self.load()
        self.assertFalse(deployed.DEBUG)
        self.assertTrue(deployed.SECURE_SSL_REDIRECT)
        self.assertTrue(deployed.SESSION_COOKIE_SECURE)
        self.assertTrue(deployed.CSRF_COOKIE_SECURE)
        self.assertEqual(deployed.ALLOWED_HOSTS, [])
        self.assertEqual(deployed.CORS_ALLOWED_ORIGINS, [])
        self.assertEqual(deployed.CSRF_TRUSTED_ORIGINS, [])
        self.assertIsNone(deployed.SECURE_PROXY_SSL_HEADER)
        self.assertFalse(deployed.USE_X_FORWARDED_HOST)
        self.assertEqual(deployed.REST_FRAMEWORK['NUM_PROXIES'], 0)

    def test_explicit_security_environment_overrides(self):
        """Deployment flags and origin lists come from environment values with clear types."""
        deployed = self.load(
            DJANGO_DEBUG='False', DJANGO_ALLOWED_HOSTS='api.example.com',
            SESSION_COOKIE_SECURE='True', CSRF_COOKIE_SECURE='True', SECURE_SSL_REDIRECT='True',
            SECURE_PROXY_SSL_HEADER='HTTP_X_FORWARDED_PROTO,https', USE_X_FORWARDED_HOST='True',
            DRF_NUM_PROXIES='1', SECURE_HSTS_SECONDS='31536000',
            SECURE_HSTS_INCLUDE_SUBDOMAINS='True', SECURE_HSTS_PRELOAD='True',
            CORS_ALLOWED_ORIGINS='https://app.example.com', CSRF_TRUSTED_ORIGINS='https://app.example.com',
            LOGIN_THROTTLE_RATE='5/min',
        )
        self.assertEqual(deployed.SECURE_PROXY_SSL_HEADER, ('HTTP_X_FORWARDED_PROTO', 'https'))
        self.assertEqual(deployed.REST_FRAMEWORK['NUM_PROXIES'], 1)
        self.assertEqual(deployed.SECURE_HSTS_SECONDS, 31536000)
        self.assertTrue(deployed.SECURE_HSTS_INCLUDE_SUBDOMAINS)
        self.assertTrue(deployed.SECURE_HSTS_PRELOAD)
        self.assertEqual(deployed.CORS_ALLOWED_ORIGINS, ['https://app.example.com'])
        self.assertEqual(deployed.LOGIN_THROTTLE_RATE, '5/min')
        self.assertEqual(deployed.ALLOWED_HOSTS, ['api.example.com'])

    def test_boolean_and_list_parsing(self):
        """Trim values and reject typos rather than silently weakening security."""
        for value, expected in ((' True ', True), ('false', False), ('1', True), ('0', False), ('', True)):
            with patch.dict(os.environ, {'TEST_FLAG': value}):
                self.assertIs(boolean_env('TEST_FLAG', True), expected)
        with patch.dict(os.environ, {'TEST_FLAG': 'private-invalid-value'}), self.assertRaises(ImproperlyConfigured) as error:
            boolean_env('TEST_FLAG', False)
        self.assertNotIn('private-invalid-value', str(error.exception))
        with patch.dict(os.environ, {'TEST_LIST': 'one, two,one, ,'}):
            self.assertEqual(list_env('TEST_LIST'), ['one', 'two'])

    def test_origins_reject_wildcards_credentials_paths_and_bad_ports(self):
        """Origin trust must not expand into wildcard or arbitrary URL matching."""
        for value in ('*', 'https://*.example.com', 'https://user:password@example.com',
                      'https://example.com/path', 'https://example.com/', 'https://example.com?secret=x',
                      'ftp://example.com', 'http://localhost:99999', 'http://localhost:bad', 'https://a b'):
            with self.subTest(value=value), patch.dict(os.environ, {'TEST_ORIGINS': value}):
                with self.assertRaises(ImproperlyConfigured):
                    origins_env('TEST_ORIGINS')
        with patch.dict(os.environ, {'TEST_ORIGINS': 'http://localhost:5173,https://example.com'}):
            self.assertEqual(origins_env('TEST_ORIGINS'), ['http://localhost:5173', 'https://example.com'])

    def test_proxy_header_and_integer_validation(self):
        """Invalid proxy trust/count and HSTS values fail without echoing input values."""
        for value in ('X-Forwarded-Proto,https', 'HTTP_X_FORWARDED_PROTO,http', 'private-invalid'):
            with patch.dict(os.environ, {'SECURE_PROXY_SSL_HEADER': value}):
                with self.assertRaises(ImproperlyConfigured):
                    proxy_ssl_header_env()
        for value in ('-1', '1.5', 'private-invalid'):
            with patch.dict(os.environ, {'TEST_INTEGER': value}):
                with self.assertRaises(ImproperlyConfigured):
                    integer_env('TEST_INTEGER', 0)

    def test_invalid_login_rates_cannot_disable_protection(self):
        """A zero budget or invalid time unit is a configuration error, not a silent bypass."""
        for value in ('', '0/min', '-1/min', '10/year', 'private-value'):
            with patch.dict(os.environ, {'LOGIN_THROTTLE_RATE': value}):
                with self.assertRaises(ImproperlyConfigured):
                    login_rate_env()

    def test_console_email_rejected_outside_development(self):
        """Console output exposes verification/reset tokens and cannot be the production mailer."""
        with self.assertRaises(ImproperlyConfigured):
            self.load(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')

    def test_production_reset_destination_requires_https(self):
        """Password-reset credentials cannot be delivered to a plaintext production URL."""
        with self.assertRaises(ImproperlyConfigured):
            self.load(PASSWORD_RESET_CONFIRM_URL='http://example.com/reset/')


@override_settings(CORS_ALLOWED_ORIGINS=['http://localhost:5173'],
                   CSRF_TRUSTED_ORIGINS=['http://localhost:5173'], CORS_ALLOW_CREDENTIALS=True,
                   CORS_ALLOW_ALL_ORIGINS=False)
class BrowserOriginTests(SimpleTestCase):
    """Check actual middleware CORS/CSRF behaviour without starting frontend code."""
    def setUp(self):
        """Create a CSRF-enforcing client; tested paths do not need database access."""
        self.client = APIClient(enforce_csrf_checks=True)

    def test_allowed_origin_can_bootstrap_csrf_with_credentials(self):
        """Return an exact allowed origin and credential permission, never a wildcard."""
        response = self.client.get('/api/auth/csrf/', HTTP_ORIGIN='http://localhost:5173')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')
        self.assertEqual(response['Access-Control-Allow-Credentials'], 'true')
        self.assertIn('origin', response['Vary'].lower())

    def test_preflight_allows_csrf_and_json_headers(self):
        """Vite can request a credentialed JSON POST carrying X-CSRFToken."""
        response = self.client.options('/api/qa/answer/', HTTP_ORIGIN='http://localhost:5173',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,x-csrftoken')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')
        self.assertIn('x-csrftoken', response['Access-Control-Allow-Headers'])

    def test_disallowed_origin_has_no_cors_permission(self):
        """A successful public response does not grant an unlisted origin browser access."""
        response = self.client.get('/api/auth/csrf/', HTTP_ORIGIN='https://untrusted.example')
        self.assertNotIn('Access-Control-Allow-Origin', response)

    def test_trusted_origin_still_requires_valid_csrf_token(self):
        """Origin allowlisting supplements rather than disables CSRF validation."""
        response = self.client.post('/api/auth/register/complete/', {}, format='json',
                                     HTTP_ORIGIN='http://localhost:5173')
        self.assertEqual(response.status_code, 403)
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.client.post('/api/auth/register/complete/', {}, format='json',
                                     HTTP_ORIGIN='http://localhost:5173', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')

    def test_valid_token_does_not_authorize_untrusted_origin(self):
        """A copied token cannot authorize an untrusted browser origin."""
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.client.post('/api/auth/register/complete/', {}, format='json',
                                     HTTP_ORIGIN='https://untrusted.example', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', response)

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=None, CSRF_COOKIE_SECURE=True)
    def test_https_redirect_and_secure_csrf_cookie(self):
        """Production HTTP redirects while HTTPS CSRF bootstrap returns a secure cookie."""
        plain = self.client.get('/api/auth/csrf/')
        self.assertEqual(plain.status_code, 301)
        self.assertTrue(plain['Location'].startswith('https://'))
        secure = self.client.get('/api/auth/csrf/', secure=True)
        self.assertEqual(secure.status_code, 200)
        self.assertTrue(secure.cookies[settings.CSRF_COOKIE_NAME]['secure'])

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=None)
    def test_untrusted_forwarded_https_cannot_bypass_redirect(self):
        """Direct-server configuration ignores a spoofed proxy HTTPS header."""
        response = self.client.get('/api/auth/csrf/', HTTP_X_FORWARDED_PROTO='https')
        self.assertEqual(response.status_code, 301)

    @override_settings(SECURE_SSL_REDIRECT=True,
                       SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
    def test_trusted_proxy_https_prevents_redirect_loop(self):
        """An opted-in proxy can report TLS termination; deployment must enforce header trust."""
        response = self.client.get('/api/auth/csrf/', HTTP_X_FORWARDED_PROTO='https')
        self.assertEqual(response.status_code, 200)

    def test_safe_account_errors_keep_allowed_cors_headers(self):
        """The browser can read a controlled failure without being granted wider origin access."""
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        with patch('accounts.views.authenticate', side_effect=RuntimeError('private-test-details')):
            response = self.client.post('/api/auth/login/', {'email': 'test@example.com', 'password': 'test'},
                format='json', HTTP_ORIGIN='http://localhost:5173', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')
        self.assertNotIn('private-test-details', response.content.decode())
