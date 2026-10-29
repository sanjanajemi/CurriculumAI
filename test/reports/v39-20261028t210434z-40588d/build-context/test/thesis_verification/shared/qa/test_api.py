"""HTTP regression tests over real RAG services with injected provider mocks.

PostgreSQL fixtures and session cookies exercise persistence, ownership and
CSRF. SDK construction is forbidden so the suite cannot spend OpenAI credit.
"""
import json
import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Conversation, Message
from chat.services import create_conversation
from qa.api_config import MAX_ANSWER_REQUEST_BYTES
from qa.fallback.common import FRIENDLY_ERROR, NOTICES
from qa.multiturn import answer_question
from qa.routing import FallbackReason
from test.thesis_verification.shared.qa.test_generation import TEXT, generation_provider
from test.thesis_verification.shared.qa.test_multiturn import external_provider
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider, source, vector


@override_settings(DEBUG=True, CACHES={
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'qa-api-tests'},
})
class AnswerAPITests(TestCase):
    """Verify the HTTP boundary without replacing business orchestration or storage."""
    @classmethod
    def setUpTestData(cls):
        """Create distinct student/admin identities in the isolated test database."""
        User = get_user_model()
        cls.student = User.objects.create_user('qa-student@example.com', 'test-only-password')
        cls.other = User.objects.create_user('qa-other@example.com', 'test-only-password')
        cls.admin = User.objects.create_superuser('qa-admin@example.com', 'test-only-password')

    def setUp(self):
        """Use real CSRF/session handling and prohibit both OpenAI SDK entry points."""
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient(enforce_csrf_checks=True)
        self.embedding, self.grounded, self.external = provider(), generation_provider(), external_provider()
        for target in ('knowledge.embeddings.openai_provider.OpenAI', 'qa.generation.openai_provider.OpenAI'):
            guard = patch(target, side_effect=AssertionError('No live OpenAI calls allowed'))
            guard.start()
            self.addCleanup(guard.stop)
        adapter = patch('qa.views.answer_question', side_effect=self.run_service)
        self.service = adapter.start()
        self.addCleanup(adapter.stop)

    def run_service(self, **kwargs):
        """Inject deterministic providers into the real multi-turn orchestration."""
        return answer_question(**kwargs, embedding_provider=self.embedding,
                               tier1_provider=self.grounded, tier2_provider=self.external)

    def token(self):
        """Obtain the existing browser CSRF token instead of disabling CSRF protection."""
        return self.client.get('/api/auth/csrf/').json()['csrfToken']

    def ask(self, data=None, **headers):
        """Submit one JSON question with a valid browser CSRF token."""
        return self.client.post('/api/qa/answer/', data or {'question': 'Explain pattern matching.'},
                                format='json', HTTP_X_CSRFTOKEN=self.token(), **headers)

    def student_conversation(self):
        """Log in the owner and create a conversation through the existing storage service."""
        self.client.force_login(self.student)
        return create_conversation(self.student)

    def evidence(self):
        """Add one indexed course chunk with location metadata for real pgvector retrieval."""
        return chunk(source(source_type='PDF'), text=TEXT, page_number=3, locator='Page 3')
























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
