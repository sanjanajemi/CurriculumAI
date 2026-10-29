"""Mocked whole-question generation, strict citation checks and encrypted persistence."""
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
from chat.models import Citation, Message
from chat.services import append_student_message, create_conversation, rename_conversation
from knowledge.models import DocumentChunk, KnowledgeSource
from qa.generation import GenerationError, generate_tier1
from qa.generation.openai_provider import OpenAITier1Provider
from qa.generation.prompts import build_prompt, validate_response
from qa.generation_config import MAX_CONTEXT_BYTES, MAX_EVIDENCE_CHUNKS, TIER_1_LABEL
from qa.retrieval import RetrievalOutcome, RetrievalStatus, retrieve
from qa.routing import RoutingOutcome, route_retrieval
from qa.retrieval_config import RetrievalConfig
from test.thesis_verification.shared.qa.test_retrieval import chunk, provider as embedding_provider, source


TEXT = 'Scala pattern matching uses match and case.'
QUESTION = 'Explain Scala pattern matching.'


def payload(answer='Use match and case. [S1]', *, marker='[S1]', quote=TEXT):
    """Build controlled structured model output for response/citation validation."""
    return {'supported': True, 'answer': answer, 'citations': [{'marker': marker, 'quote': quote}]}


def generation_provider(value=None):
    """Return a mocked structured-generation provider for grounding/citation tests."""
    return Mock(generate=Mock(return_value=payload() if value is None else value))


class GenerationPromptTests(SimpleTestCase):
    def setUp(self):
        self.evidence = (SimpleNamespace(text=TEXT), SimpleNamespace(text='A second course excerpt.'))

    def error(self, value, code='INVALID_CITATION'):
        """Assert prompt/response validation raises the expected safe generation error."""
        with self.assertRaises(GenerationError) as caught:
            validate_response(value, self.evidence)
        self.assertEqual(caught.exception.code, code)

















class ConstructorCitationRegressionTests(SimpleTestCase):
    """Protect the citation-array contract that a supported multipart answer violated.

    These source-like fixtures and controlled model outputs require no database
    or provider calls. A marker may recur in the answer, but only once in citations.
    """

    def setUp(self):
        """Keep each constructor claim in a known contiguous evidence passage."""
        self.question = (
            'Where is the primary constructor defined, how many primary and auxiliary '
            'constructors can a class have, and what must an auxiliary constructor call?'
        )
        self.primary = 'The primary constructor and the class share the same body.'
        self.counts = 'A class has one primary constructor and may have any number of auxiliary constructors.'
        self.delegation = 'An auxiliary constructor must call a previously defined constructor.'
        self.example = 'The auxiliary constructor explicitly calls the primary constructor with this().'
        self.evidence = (
            SimpleNamespace(text='\n'.join((self.primary, self.counts, self.delegation))),
            SimpleNamespace(text=self.example),
        )







@override_settings(OPENAI_API_KEY='test-only-not-a-real-key', OPENAI_CHAT_MODEL='gpt-6-luna')
class Tier1ProviderTests(TestCase):
    def setUp(self):
        self.prompt = build_prompt(QUESTION, (SimpleNamespace(text=TEXT),))

    def response(self, **changes):
        """Construct controlled SDK/HTTP response data for adapter validation."""
        fields = dict(status='completed', output_text=json.dumps(payload()), output=[
            SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])
        fields.update(changes)
        return SimpleNamespace(**fields)







@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class GroundedGenerationTests(TestCase):
    def setUp(self):
        self.source = source(source_type='PDF', title='Scala course PDF')
        self.chunk = chunk(self.source, page_number=4, locator='Page 4', metadata={'locations': [{'page': 4}]})
        self.decision = self.route()
        self.provider = generation_provider()

    def route(self, *, top_k=5):
        """Obtain a routing decision for controlled question/evidence fixtures."""
        result = retrieve(QUESTION, provider=embedding_provider(), config=RetrievalConfig(top_k=top_k))
        self.assertEqual(result.status, RetrievalStatus.SUCCESS)
        decision = route_retrieval(result)
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_1)
        return decision

    def generate(self, **kwargs):
        """Exercise generation with controlled evidence/context and injected provider
        output.
        """
        return generate_tier1(QUESTION, self.decision, provider=self.provider, **kwargs)

    def assert_error(self, code, **kwargs):
        """Assert generation rejects the fixture with the expected controlled error code."""
        with self.assertRaises(GenerationError) as caught:
            self.generate(**kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def student_context(self):
        """Prepare an owned unanswered student turn for Tier 1 persistence tests."""
        user = get_user_model().objects.create_user(email='student@example.com', password='test-password-582')
        conversation = create_conversation(user)
        turn = append_student_message(user, conversation.pk, QUESTION)
        return user, conversation, turn



























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
