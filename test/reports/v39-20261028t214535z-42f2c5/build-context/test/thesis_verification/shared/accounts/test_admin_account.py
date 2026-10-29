"""Admin own-account security regression tests with locmem email and isolated PostgreSQL.

All credentials/codes are synthetic. No SMTP, OpenAI or application data is used.
"""
import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.hashers import check_password, make_password
from django.core import mail
from django.db import IntegrityError
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import admin_account
from accounts.models import AdminEmailChangeVerification
from test.thesis_verification.shared.accounts.test_account_management import PhaseFiveTestCase


class AdminAccountSecurityTests(PhaseFiveTestCase):
    """Exercise role/session/CSRF boundaries and server-side sequential proof."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def confirm(self, **data):
        return self.mutate('admin/email/confirm-password/', {'current_password': self.password, **data})

    def send_code(self, email='replacement@example.com'):
        return self.mutate('admin/email/request-code/', {'email': email})

    def code(self):
        """Read the isolated test outbox, never a real mailbox or production log."""
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)

    def start(self):
        self.assertEqual(self.confirm().status_code, 200)
        self.assertEqual(self.send_code().status_code, 202)
        return self.code()

    def verify(self, code, **data):
        return self.mutate('admin/email/verify/', {'code': code, **data})




























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
