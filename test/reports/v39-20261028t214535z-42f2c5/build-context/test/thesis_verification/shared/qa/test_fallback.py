"""Mocked external generation, reason-preserving notices and citation-free persistence."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError, IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings

from chat.encryption import ChatEncryptionError, conversation_title, message_content
from chat.models import Citation, Conversation, Message
from chat.serializers import MessageSerializer
from chat.services import append_student_message, create_conversation, rename_conversation
from qa.answers import generate_routed_answer
from qa.fallback import FallbackStatus, generate_tier2
from qa.fallback.common import FRIENDLY_ERROR, NOTICES
from qa.fallback.openai_provider import OpenAITier2Provider
from qa.fallback.prompts import build_prompt, validate_response
from qa.generation import GenerationError
from qa.generation_config import TIER_2_LABEL
from qa.retrieval import RetrievalOutcome, RetrievalStatus, retrieve
from qa.routing import FallbackReason, RoutingOutcome, route_question, route_retrieval
from qa.routing_config import RoutingConfig
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider as embedding_provider, source


QUESTION = 'Explain Scala pattern matching.'
BODY = 'Pattern matching chooses a case based on the value being matched.'


def decision(status=RetrievalStatus.NO_RESULTS):
    """Build a consistent routing-decision fixture for tier/reason validation."""
    return route_retrieval(RetrievalOutcome(status, (), ''))


def provider():
    """Return an injected provider fixture so tests make no paid external call."""
    return Mock(generate=Mock(return_value={'answer': BODY}))


class FallbackPromptTests(SimpleTestCase):
    pass








@override_settings(OPENAI_API_KEY='test-only-not-real', OPENAI_CHAT_MODEL='gpt-6-luna')
class Tier2ProviderTests(TestCase):
    def response(self, **changes):
        """Construct controlled SDK/HTTP response data for adapter validation."""
        fields = dict(status='completed', output_text=json.dumps({'answer': BODY}), output=[
            SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])
        fields.update(changes)
        return SimpleNamespace(**fields)






@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class FallbackGenerationTests(TestCase):
    def setUp(self):
        self.provider = provider()
        self.decision = decision()

    def generate(self, **kwargs):
        """Exercise generation with controlled evidence/context and injected provider
        output.
        """
        return generate_tier2(QUESTION, self.decision, provider=self.provider, **kwargs)

    def student(self):
        """Prepare an authenticated owner/question fixture for encrypted persistence tests."""
        user = get_user_model().objects.create_user(email='student@example.com', password='test-password-393')
        conversation = create_conversation(user)
        turn = append_student_message(user, conversation.pk, QUESTION)
        return user, conversation, turn

    def assert_failure(self, result, code):
        """Assert the controlled operation fails with the expected safe category."""
        self.assertEqual(result.status, FallbackStatus.FAILURE)
        self.assertEqual(result.error_code, code)
        self.assertEqual(result.message, FRIENDLY_ERROR)
        self.assertIsNone(result.answer)
        self.assertIsNone(result.assistant_message_id)
        self.assertEqual(result.citations, ())





















@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class RoutedAnswerTests(TestCase):
    pass









# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
