"""Technical recovery through real retrieval/HTTP/encrypted storage, with zero external calls."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Conversation, Message
from chat.services import append_assistant_message, append_student_message, create_conversation
from knowledge.models import KnowledgeSource
from qa.answers import generate_routed_answer
from qa.diagnostics import answer_diagnostics
from qa.fallback.common import FallbackStatus, NOTICES
from qa.fallback.service import generate_tier2
from qa.generation.common import GenerationError
from qa.generation.service import _load_evidence
from qa.models import GenerationConfiguration
from qa.multiturn import answer_question
from qa.retrieval import RetrievalStatus
from qa.routing import FallbackReason, RoutingOutcome, route_question
from test.thesis_verification.shared.qa.test_generation import TEXT, QUESTION, payload
from test.thesis_verification.shared.qa.test_retrieval import source, chunk, provider as embedding_provider


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(), OPENAI_CHAT_MODEL='gpt-6-luna',
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class TechnicalRecoveryTests(TestCase):
    def setUp(self):
        self.row = chunk(source(), text=TEXT)
        self.user = get_user_model().objects.create_user('recovery@example.com')
        self.embed = embedding_provider()
        self.grounded = Mock(generate=Mock(return_value=payload()))
        self.external = Mock(generate=Mock(return_value={'answer': 'A general programming explanation.'}))
        for name in ('qa.generation.openai_provider.OpenAI', 'knowledge.embeddings.openai_provider.OpenAI'):
            guard = patch(name, side_effect=AssertionError('Live API calls are forbidden'))
            guard.start()
            self.addCleanup(guard.stop)
        cache.clear()
        self.addCleanup(cache.clear)

    def ask(self, **kwargs):
        return answer_question(QUESTION, embedding_provider=self.embed, tier1_provider=self.grounded,
                               tier2_provider=self.external, **kwargs)

    def assert_recovered(self, response, reason):
        result = response.result
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.tier, 'TIER_2')
        self.assertEqual(result.fallback_reason, reason)
        self.assertEqual(result.explanation, NOTICES[reason])
        self.assertEqual(result.label, 'Tier 2 · General AI Answer')
        self.assertEqual(result.citations, ())
        self.embed.embed_batch.assert_called_once()
        self.external.generate.assert_called_once()
        prompt = json.loads(self.external.generate.call_args.args[0].input)
        self.assertEqual(prompt['question'], QUESTION)
        self.assertNotIn('evidence', prompt)
        self.assertNotIn(TEXT, json.dumps(prompt))




















@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class TechnicalRecoveryMigrationTests(TransactionTestCase):
    pass


# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
