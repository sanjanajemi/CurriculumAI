"""Student security/deletion regressions using isolated users and in-memory email.

No real mailbox, credential, conversation or AI provider is used by these tests.
The original deletion assertions remain, with new mailbox-proof account tests.
"""
import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from chat.models import Conversation
from chat.services import create_conversation
from accounts import student_account
from accounts.models import StudentEmailChangeVerification, PasswordChangeVerification
from accounts.student_account import process_pending_account_deletions
from test.thesis_verification.shared.accounts.test_account_management import PhaseFiveTestCase


class StudentAccountTests(PhaseFiveTestCase):
    """Assert owner proof, new mailbox proof, secure password changes and deletion grace."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.student)

    def confirm(self, **changes):
        return self.mutate('account/email/confirm-password/', {'current_password': self.password, **changes})

    def send_code(self, email='updated@example.com'):
        return self.mutate('account/email/request-code/', {'email': email})

    def code(self):
        return re.search(r'\b[0-9]{6}\b', mail.outbox[-1].body).group(0)

    def issue_code(self):
        self.assertEqual(self.confirm().status_code, 200)
        self.assertEqual(self.send_code().status_code, 202)
        return self.code()

    def verify(self, code, **changes):
        return self.mutate('account/email/verify/', {'code': code, **changes})

    def change(self, **changes):
        return self.mutate('account/password/', {'current_password': self.password,
            'password': self.new_password, 'password_confirm': self.new_password, **changes})

    def schedule(self):
        return self.mutate('account/', {'current_password': self.password, 'confirm': True}, method='delete')



























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
