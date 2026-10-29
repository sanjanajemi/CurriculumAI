"""Synthetic existing/new chat comparisons and content-free failure logging.

Real PostgreSQL retrieval/encrypted persistence run only in Django's test database;
both OpenAI SDK entry points are forbidden and all provider results are injected.
These tests establish application contracts, not live model reliability.
"""
from copy import deepcopy
import json
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Conversation, Message
from chat.services import append_assistant_message, append_student_message, create_conversation
from qa.diagnostics import answer_diagnostics, capture_error, stage
from qa.fallback.common import failure
from qa.generation.common import GenerationError
from qa.multiturn import answer_question
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider, source, vector


QUESTION = 'Give me example of Scala data types in a bullet format'
PREVIOUS = 'What is the difference between val and var in Scala?'
TEXT = 'Scala data types include Int for whole numbers and String for text.'
ANSWER = '- Int represents whole numbers. [S1]\n- String represents text. [S1]'


def valid_payload():
    """Repeated inline references deliberately share one valid citation entry."""
    return {'supported': True, 'answer': ANSWER,
            'citations': [{'marker': '[S1]', 'quote': TEXT}]}


class DiagnosticIsolationTests(SimpleTestCase):
    pass



@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
                   ROUTING_MIN_SIMILARITY=None, RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='',
                   CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                       'LOCATION': 'conversation-diagnostic-tests'}})
class ConversationDiagnosticTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('diagnostics@example.com', 'test-only-password')
        self.material = chunk(source(), text=TEXT)
        chunk(source(title='Scala variables'), text='A var can be reassigned; a val cannot.', values=vector(0, 1))
        self.embedding = provider()
        self.grounded = Mock(generate=Mock(return_value=valid_payload()))
        self.external = Mock(generate=Mock(return_value={'answer': 'An external explanation.'}))
        for target in ('knowledge.embeddings.openai_provider.OpenAI', 'qa.generation.openai_provider.OpenAI'):
            guard = patch(target, side_effect=AssertionError('No live OpenAI calls allowed'))
            guard.start()
            self.addCleanup(guard.stop)
        cache.clear()
        self.addCleanup(cache.clear)

    def existing_chat(self):
        """Build the reported preceding topic, including an old marker excluded from evidence."""
        chat = create_conversation(self.user)
        append_student_message(self.user, chat.pk, PREVIOUS)
        append_assistant_message(self.user, chat.pk, 'A val cannot be reassigned. [S99]', tier='TIER_1')
        return chat

    def ask(self, conversation_id, question=QUESTION, **kwargs):
        return answer_question(question, user=self.user, conversation_id=conversation_id,
                               embedding_provider=self.embedding, tier1_provider=self.grounded,
                               tier2_provider=self.external, **kwargs)

    def http_failure(self, chat, expected_status=503):
        """Exercise HTTP orchestration and parse its failure or citation-recovery log."""
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        with patch('qa.views.answer_question', side_effect=lambda **kwargs: answer_question(
                **kwargs, embedding_provider=self.embedding, tier1_provider=self.grounded,
                tier2_provider=self.external)), self.assertLogs('qa.diagnostics', level='WARNING') as logs:
            response = client.post('/api/qa/answer/', {'question': QUESTION, 'conversation_id': str(chat.pk)},
                                   format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, expected_status)
        self.assertEqual(len(logs.records), 1)
        record = json.loads(logs.records[0].getMessage())
        serialized = logs.records[0].getMessage()
        for sensitive in (QUESTION, PREVIOUS, TEXT, ANSWER, self.user.email, str(chat.pk), 'S99', 'private-error'):
            self.assertNotIn(sensitive, serialized)
        self.assertNotIn('error_code', response.json())
        self.assertNotIn(record['request_id'], response.content.decode())
        return response, record










    def bad_quote(self):
        """A known marker with a nonblank paraphrase qualifies for one regeneration."""
        value = valid_payload()
        value['citations'][0]['quote'] = 'Paraphrased evidence that is not present.'
        return value











# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
