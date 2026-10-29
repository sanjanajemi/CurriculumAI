"""Login abuse regression tests with isolated cache state and synthetic credentials."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.throttles import LoginThrottle


@override_settings(LOGIN_THROTTLE_RATE='2/min', CACHES={
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'login-throttle-tests'},
})
class LoginThrottleTests(TestCase):
    """Verify uniform per-IP budgets without querying or caching submitted identities."""
    def setUp(self):
        """Use the real CSRF HTTP flow and isolate all request-budget entries."""
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient(enforce_csrf_checks=True)
        backend = patch('accounts.views.authenticate', return_value=None)
        self.authenticate = backend.start()
        self.addCleanup(backend.stop)

    def login(self, email='unknown@example.com', **headers):
        """Submit a failed login while preserving the normal CSRF requirement."""
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        return self.client.post('/api/auth/login/', {'email': email, 'password': 'private-test-password'},
                                format='json', HTTP_X_CSRFTOKEN=token, **headers)

    def test_limit_returns_429_before_authentication(self):
        """A depleted IP budget prevents more password checks and supplies Retry-After."""
        self.assertEqual(self.login('first@example.com').status_code, 401)
        self.assertEqual(self.login('second@example.com').status_code, 401)
        response = self.login('third@example.com')
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response['Retry-After']), 0)
        self.assertEqual(self.authenticate.call_count, 2)
        self.assertNotIn('third@example.com', response.content.decode())
        self.assertNotIn('private-test-password', response.content.decode())

    @override_settings(LOGIN_THROTTLE_RATE='1/hour')
    def test_rate_is_configurable(self):
        """Rate settings are read per throttle instance rather than fixed at import time."""
        throttle = LoginThrottle()
        self.assertEqual((throttle.num_requests, throttle.duration), (1, 3600))
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login().status_code, 429)

    def test_forwarded_header_cannot_reset_direct_client_budget(self):
        """With zero trusted proxies a client cannot evade limits by spoofing its address."""
        self.login(HTTP_X_FORWARDED_FOR='203.0.113.1')
        self.login(HTTP_X_FORWARDED_FOR='203.0.113.2')
        self.assertEqual(self.login(HTTP_X_FORWARDED_FOR='203.0.113.3').status_code, 429)
        self.assertEqual(self.login(REMOTE_ADDR='203.0.113.4').status_code, 401)

    def test_budget_resets_after_window(self):
        """The cache budget expires after its window, avoiding a permanent account lockout."""
        with patch.object(LoginThrottle, 'timer', return_value=0):
            self.login()
            self.login()
            self.assertEqual(self.login().status_code, 429)
        with patch.object(LoginThrottle, 'timer', return_value=61):
            self.assertEqual(self.login().status_code, 401)

    def test_cache_contains_only_ip_key_and_request_times(self):
        """Neither credentials nor an email-derived identifier are retained in the budget."""
        self.login('private-student@example.com')
        entry = cache.get('throttle_login_127.0.0.1')
        self.assertIsInstance(entry, list)
        self.assertEqual(len(entry), 1)
        self.assertTrue(all(isinstance(value, (float, int)) for value in entry))

    def test_unknown_and_existing_inputs_get_identical_failure(self):
        """The throttle does not select a different response based on mailbox existence."""
        first = self.login('existing@example.com')
        second = self.login('absent@example.com')
        self.assertEqual(first.json(), second.json())
        self.assertEqual(first.json(), {'detail': 'Invalid email or password.'})
