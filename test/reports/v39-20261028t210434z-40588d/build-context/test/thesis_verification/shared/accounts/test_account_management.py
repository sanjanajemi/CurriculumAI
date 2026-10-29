"""Isolated password recovery and own-account mutation regressions."""

import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.core.servers.basehttp import WSGIRequestHandler
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from chat.models import Citation, Conversation, Message
from knowledge.models import KnowledgeSource
from accounts.models import PendingEmailVerification


@override_settings(
    MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}},
    CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'phase-five-tests',
    }},
)
class PhaseFiveTestCase(TestCase):
    password = 'Original-Orbit!Quartz-47'
    new_password = 'Changed-Orbit!Quartz-86'

    @classmethod
    def setUpTestData(cls):
        """Prepare isolated PhaseFiveTestCase fixtures for repeatable regression checks."""
        User = get_user_model()
        cls.student = User.objects.create_user('student@example.com', cls.password)
        cls.other = User.objects.create_user('other@example.com', cls.password)
        cls.admin = User.objects.create_superuser('admin@example.com', cls.password)

    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)

    def tearDown(self):
        """Release this test fixture's resources without deleting unrelated application
        data.
        """
        cache.clear()

    def mutate(self, path, data, method='post', client=None, **headers):
        """Send a session/CSRF-aware API mutation with controlled fixture input."""
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return getattr(client, method)(
            '/api/auth/' + path, data, format='json', HTTP_X_CSRFTOKEN=token, **headers
        )

    def issue_reset(self, email=None, **headers):
        """Capture a reset link delivered to the fixture mailbox."""
        response = self.mutate('password-reset/request/', {'email': email or self.student.email}, **headers)
        self.assertEqual(response.status_code, 202)
        link = re.search(r'https?://\S+', mail.outbox[-1].body).group(0)
        query = parse_qs(urlsplit(link).fragment)
        return link, {'uid': query['uid'][0], 'token': query['token'][0]}

    def confirm_reset(self, proof, **changes):
        """Submit controlled reset credentials and replacement passwords through the API."""
        data = {**proof, 'password': self.new_password, 'password_confirm': self.new_password}
        data.update(changes)
        return self.mutate('password-reset/confirm/', data)

    def change_admin_email(self, email):
        """Use both current-password and NEW-mailbox proof; capture only a synthetic code."""
        self.assertEqual(self.mutate('admin/email/confirm-password/', {'current_password': self.password}).status_code, 200)
        self.assertEqual(self.mutate('admin/email/request-code/', {'email': email}).status_code, 202)
        code = re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)
        return self.mutate('admin/email/verify/', {'code': code})


class PasswordRecoveryTests(PhaseFiveTestCase):
    pass


















class AccountManagementTests(PhaseFiveTestCase):
    pass













# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
