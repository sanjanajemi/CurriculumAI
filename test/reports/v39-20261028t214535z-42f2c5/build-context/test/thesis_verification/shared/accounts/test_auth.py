"""Session login/logout, CSRF and role-boundary tests with synthetic accounts."""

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













# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
