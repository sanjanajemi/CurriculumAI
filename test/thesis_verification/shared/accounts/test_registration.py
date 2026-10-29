"""Hashed registration challenges, cooldowns, attempt limits and verified session login."""

import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import PendingEmailVerification
from accounts.registration import (
    CODE_LIFETIME, COMPLETION_LIFETIME, MAX_INCORRECT_ATTEMPTS,
    REGISTRATION_SESSION_KEY, RESEND_COOLDOWN,
)


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
    CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'registration-tests',
    }},
)
class RegistrationTests(TestCase):
    email = 'new.student@example.com'
    password = 'Vivid-Orbit!Quartz-47'

    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def tearDown(self):
        """Release this test fixture's resources without deleting unrelated application
        data.
        """
        cache.clear()

    def post(self, step, data, client=None):
        """Submit a controlled registration API payload with the fixture session/CSRF
        state.
        """
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return client.post(
            f'/api/auth/register/{step}/', data, format='json', HTTP_X_CSRFTOKEN=token
        )

    def request_code(self, email=None):
        """Request a fixture email-verification challenge through the API."""
        response = self.post('request-code', {'email': email or self.email})
        self.assertEqual(response.status_code, 202)
        return response

    def delivered_code(self):
        """Read the verification code from Django's isolated test mail outbox."""
        match = re.search(r'code is: ([0-9]{6})', mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def verify(self):
        """Submit the fixture verification code and retain the resulting session grant."""
        response = self.post('verify-code', {'email': self.email, 'code': self.delivered_code()})
        self.assertEqual(response.status_code, 200)
        return response

    def complete(self, **changes):
        """Exercise account completion using the fixture client's verified session."""
        data = {'email': self.email, 'password': self.password, 'password_confirm': self.password}
        data.update(changes)
        return self.post('complete', data)


























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
