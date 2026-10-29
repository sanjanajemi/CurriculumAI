"""Runtime model choice, permissions, audit and real service paths with mocked SDK transport."""
import json
from contextvars import Context
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Message
from chat.services import create_conversation
from qa.diagnostics import answer_diagnostics
from qa.generation.common import GenerationError
from qa.generation.openai_provider import OpenAITier1Provider
from qa.fallback.openai_provider import OpenAITier2Provider
from qa.model_selection import (APPROVED_IDS, begin_generation_request, change_generation_model,
                              configuration_response, end_generation_request, generation_model)
from qa.models import GenerationConfiguration, GenerationModelChange
from qa.multiturn import answer_question
from test.thesis_verification.shared.qa.test_generation import QUESTION, TEXT, payload
from test.thesis_verification.shared.qa.test_retrieval import chunk, source, provider as embedding_provider

PATH = '/api/qa/admin/model-configuration/'


@override_settings(OPENAI_CHAT_MODEL='gpt-6-luna', OPENAI_API_KEY='synthetic-only',
                   CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class GenerationModelSelectionTests(TestCase):
    def setUp(self):
        self.administrator = get_user_model().objects.create_user('model-admin@example.com', is_staff=True)
        self.student = get_user_model().objects.create_user('model-student@example.com')
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.administrator)

    def save(self, body=None):
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        return self.client.patch(PATH, body if body is not None else {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-6-sol', 'confirm': True}, format='json', HTTP_X_CSRFTOKEN=token)












    def sdk_response(self, value):
        return SimpleNamespace(status='completed', output_text=json.dumps(value), output=[
            SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])









@override_settings(OPENAI_CHAT_MODEL='gpt-6-luna', OPENAI_API_KEY='synthetic-only', CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class GenerationConfigurationMigrationTests(TransactionTestCase):
    pass



# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
