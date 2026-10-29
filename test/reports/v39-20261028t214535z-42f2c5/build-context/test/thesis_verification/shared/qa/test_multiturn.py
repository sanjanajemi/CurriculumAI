"""Bounded guest/owner context, retry anchors and encrypted multi-turn persistence."""
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.test import SimpleTestCase, TestCase, override_settings

from chat.encryption import ChatEncryptionError, message_content
from chat.models import Citation, Conversation, Message
from chat.services import (append_assistant_message, append_student_message,
                           create_conversation)
from knowledge.embedding_config import EMBEDDING_MAX_INPUT_BYTES
from qa.context import (ContextError, ContextTurn, ContextWindow, context_configuration,
                      guest_context, retrieval_query, stored_context)
from qa.context_config import ContextConfig, MAX_GUEST_HISTORY_MESSAGES
from qa.fallback.common import FallbackStatus, FRIENDLY_ERROR, NOTICES
from qa.fallback.prompts import build_prompt as external_prompt
from qa.generation.common import GenerationError
from qa.generation.prompts import build_prompt as grounded_prompt, validate_response
from qa.multiturn import answer_question
from qa.retrieval import RetrievalOutcome, RetrievalStatus
from qa.routing import FallbackReason, route_retrieval
from test.thesis_verification.shared.qa.test_generation import TEXT, generation_provider, payload
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider as embedding_provider, source


FIRST = 'What is pattern matching?'
FOLLOW_UP = 'Explain that more simply.'
HISTORY = [{'role': 'user', 'content': FIRST},
           {'role': 'assistant', 'content': 'Pattern matching selects a case. [S99]'}]


def external_provider():
    """Return a mocked external-generation provider for multi-turn fallback tests."""
    return Mock(generate=Mock(return_value={'answer': 'It selects a case based on the value.'}))


class ConversationContextTests(SimpleTestCase):
    pass



















@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(), ROUTING_MIN_SIMILARITY=None,
                   RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class MultiTurnRAGTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email='multi@example.com', password='test-password')
        self.other = get_user_model().objects.create_user(email='other@example.com', password='test-password')
        self.conversation = create_conversation(self.user)
        self.sdk = patch('qa.generation.openai_provider.OpenAI').start()
        self.addCleanup(patch.stopall)

    def run_question(self, question=FOLLOW_UP, **kwargs):
        """Exercise the full multi-turn service using injected provider fixtures."""
        return answer_question(question, user=self.user, conversation_id=self.conversation.pk,
                               tier2_provider=kwargs.pop('tier2_provider', external_provider()), **kwargs)

    def history(self, count=1):
        """Read the fixture owner's persisted turns for duplicate/encryption assertions."""
        for index in range(count):
            append_student_message(self.user, self.conversation.pk, FIRST if not index else f'Question {index}')
            append_assistant_message(self.user, self.conversation.pk, f'Old answer {index} [S99]',
                                     tier=Message.Tier.TIER_1)



























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
