"""Record-bound Fernet encryption and owned conversation persistence regressions."""

import uuid
from datetime import timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import OperationalError, connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from knowledge.models import KnowledgeSource
from chat import services
from chat.encryption import (
    ChatEncryptionError, conversation_title, decrypt_text, encrypt_text,
    message_content, message_context, title_context,
)
from chat.models import Citation, Conversation, Message
from chat.selectors import conversations_for_user


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class ChatEncryptionTests(SimpleTestCase):
    pass







@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class ConversationStorageTests(TestCase):
    password = 'Phase-Six-Orbit!Quartz-57'

    @classmethod
    def setUpTestData(cls):
        """Prepare isolated ConversationStorageTests fixtures for repeatable regression
        checks.
        """
        User = get_user_model()
        cls.owner = User.objects.create_user('owner@example.com', cls.password)
        cls.other = User.objects.create_user('other@example.com')
        cls.staff = User.objects.create_user('staff@example.com', is_staff=True)
        cls.admin = User.objects.create_superuser('admin@example.com')
        cls.super_only = User.objects.create_user('super@example.com', is_superuser=True)
        cls.disabled = User.objects.create_user('disabled@example.com', is_active=False)
        cls.conversation = services.create_conversation(cls.owner)
        cls.other_chat = services.create_conversation(cls.other)

    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.owner)

    def detail(self, conversation=None):
        """Read the fixture conversation through its owner-authorized API route."""
        return f'/api/chat/conversations/{(conversation or self.conversation).pk}/'

    def mutate(self, path, data=None, *, method='post', client=None, **headers):
        """Send a session/CSRF-aware API mutation with controlled fixture input."""
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return getattr(client, method)(path, data or {}, format='json', HTTP_X_CSRFTOKEN=token, **headers)

    def add_student(self, content='Explain pattern matching in Scala.', conversation=None):
        """Append an encrypted fixture student turn through the chat service."""
        return services.append_student_message(self.owner, (conversation or self.conversation).pk, content)

    def add_assistant(self, content='Pattern matching compares values to patterns.'):
        """Append a trusted encrypted fixture assistant turn through the chat service."""
        return services.append_assistant_message(self.owner, self.conversation.pk, content, tier=Message.Tier.TIER_1)































# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
