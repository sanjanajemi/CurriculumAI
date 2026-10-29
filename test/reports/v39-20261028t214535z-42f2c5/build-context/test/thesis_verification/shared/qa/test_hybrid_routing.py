"""Exercise hybrid routing through real pgvector retrieval and mocked generation.

These isolated database tests verify candidate dispatch, strict support outcomes,
fail-closed validation and encrypted persistence. Live-model semantic accuracy
requires separate evaluation; deterministic mocks cannot establish that quality.
"""
import json
import math
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import DatabaseError
from django.test import TestCase, override_settings

from chat.encryption import message_content
from chat.models import Citation, Conversation, Message
from chat.services import create_conversation
from knowledge.models import DocumentChunk, KnowledgeSource
from qa.fallback.common import FallbackStatus, FRIENDLY_ERROR, NOTICES
from qa.multiturn import answer_question
from qa.routing import FallbackReason
from test.thesis_verification.shared.qa.test_generation import generation_provider, payload
from test.thesis_verification.shared.qa.test_multiturn import external_provider
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider as embedding_provider, source, vector


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
                   ROUTING_MIN_SIMILARITY='0.70', RETRIEVAL_TOP_K='5',
                   RETRIEVAL_MAX_DISTANCE='')
class HybridRoutingTests(TestCase):
    """Verify the production orchestration with all top-five course candidates."""

    def setUp(self):
        """Build deterministic cosine scores below the former gate; block SDK creation."""
        for target in ('knowledge.embeddings.openai_provider.OpenAI',
                       'qa.generation.openai_provider.OpenAI'):
            guard = patch(target, side_effect=AssertionError('Live OpenAI is forbidden.'))
            guard.start()
            self.addCleanup(guard.stop)
        self.material = source(source_type='PPTX', title='Scala course evidence')
        texts = (
            'Scala uses val for values that cannot be reassigned.',
            'Scala uses var for variables that can be reassigned.',
            'Each Counter instance maintains its own state.',
            'Recursive calls move closer to a base case.',
            'Filtering selects elements that satisfy a Boolean predicate.',
        )
        self.rows = [chunk(self.material, index=index, text=text,
                           values=vector(score, math.sqrt(1 - score ** 2)),
                           slide_number=index + 1, locator=f'Slide {index + 1}',
                           metadata={'section': 'Scala basics'})
                     for index, (text, score) in enumerate(zip(texts, (.626, .60, .45, .40, .322)))]
        self.student = get_user_model().objects.create_user(
            email='hybrid-student@example.com', password='test-only-password')

    def supported(self, position=5):
        """Return model-controlled support with a valid quote from its ranked chunk."""
        return payload(f'Course explanation. [S{position}]', marker=f'[S{position}]',
                       quote=self.rows[position - 1].text)

    def ask(self, question, value, *, authenticated=False, grounded=None, embed=None):
        """Call the unchanged orchestrator; inject every external provider explicitly."""
        conversation = create_conversation(self.student) if authenticated else None
        embed = embedding_provider() if embed is None else embed
        grounded = generation_provider(value) if grounded is None else grounded
        external = external_provider()
        response = answer_question(
            question, user=self.student if authenticated else AnonymousUser(),
            conversation_id=conversation.pk if conversation else None,
            embedding_provider=embed, tier1_provider=grounded, tier2_provider=external)
        return response, conversation, embed, grounded, external

    def assert_insufficient(self, result):
        """Semantic refusal retains the existing external label, reason and no citations."""
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.tier, 'TIER_2')
        self.assertEqual(result.fallback_reason, FallbackReason.INSUFFICIENT_EVIDENCE)
        self.assertEqual(result.explanation, NOTICES[FallbackReason.INSUFFICIENT_EVIDENCE])
        self.assertEqual(result.citations, ())














# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
