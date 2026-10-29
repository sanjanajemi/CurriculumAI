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
from .test_generation import generation_provider, payload
from .test_multiturn import external_provider
from .test_retrieval import chunk, provider as embedding_provider, source, vector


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

    #Final — Chapter 5 §5.4: supported evidence is not rejected by the diagnostic similarity cutoff
    def test_low_similarity_supported_answer_reaches_both_validation_layers(self):
        """A valid answer citing score 0.322 succeeds after routing AND generation checks."""
        response, _, embed, grounded, external = self.ask('What does filtering do?', self.supported())
        self.assertEqual(response.result.tier, 'TIER_1')
        citation, = response.result.citations
        self.assertEqual(citation.chunk_id, self.rows[4].pk)
        self.assertEqual(citation.source_identifier_snapshot, self.material.pk)
        self.assertEqual(citation.source_title_snapshot, self.material.title)
        self.assertEqual(citation.slide_number_snapshot, 5)
        self.assertEqual(citation.original_filename_snapshot, 'material.pptx')
        self.assertEqual(citation.locator_snapshot, 'Slide 5')
        data = json.loads(grounded.generate.call_args.args[0].input)
        self.assertEqual(data['evidence'], [
            {'marker': f'[S{i + 1}]', 'text': row.text} for i, row in enumerate(self.rows)])
        embed.embed_batch.assert_called_once()
        grounded.generate.assert_called_once()
        external.generate.assert_not_called()
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())

    #Final — Chapter 5 §5.4: high similarity does not bypass whole-question support assessment
    def test_high_similarity_still_requires_semantic_support(self):
        """Near-domain similarity cannot overrule a supported=false assessment."""
        DocumentChunk.objects.filter(pk=self.rows[0].pk).update(
            embedding=vector(.98, math.sqrt(1 - .98 ** 2)))
        response, _, embed, grounded, external = self.ask(
            'Explain lock-free concurrent mutation.',
            {'supported': False, 'answer': 'Not covered by these excerpts.', 'citations': []})
        self.assert_insufficient(response.result)
        embed.embed_batch.assert_called_once()
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()

    def test_fully_supported_multipart_question_is_accepted(self):
        """Both requested definitions can remain Tier 1 with their own valid citations."""
        value = {'supported': True,
                 'answer': 'val cannot be reassigned. [S1] var can be reassigned. [S2]',
                 'citations': [{'marker': f'[S{i + 1}]', 'quote': self.rows[i].text} for i in (0, 1)]}
        response, _, _, grounded, external = self.ask('Explain both val and var.', value)
        self.assertEqual(response.result.tier, 'TIER_1')
        self.assertEqual([c.chunk_id for c in response.result.citations],
                         [self.rows[0].pk, self.rows[1].pk])
        instructions = grounded.generate.call_args.args[0].instructions
        self.assertIn('EVERY SUBSTANTIVE PART', instructions)
        self.assertIn('ALL its substantive parts', instructions)
        external.generate.assert_not_called()

    def test_partial_support_dispatches_external_without_course_citations(self):
        """A supported filtering definition cannot cover an absent fold implementation."""
        response, _, _, grounded, external = self.ask(
            'Explain filtering and implement a fold.',
            {'supported': False, 'answer': 'Only filtering is covered.', 'citations': []})
        self.assert_insufficient(response.result)
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()
        self.assertFalse(Citation.objects.exists())

    def test_normal_top_five_preserve_cosine_order_without_a_floor(self):
        """Mixed scores, including a negative fifth candidate, survive in retrieval order."""
        for row, score in zip(self.rows, (.95, .69, .45, .322, -.10)):
            DocumentChunk.objects.filter(pk=row.pk).update(
                embedding=vector(score, math.sqrt(1 - score ** 2)))
        chunk(self.material, index=5, values=vector(-.20, math.sqrt(.96)), text='Outside top five.')
        response, _, _, grounded, _ = self.ask('Explain filtering.', self.supported())
        self.assertEqual(response.result.tier, 'TIER_1')
        evidence = json.loads(grounded.generate.call_args.args[0].input)['evidence']
        self.assertEqual([e['text'] for e in evidence], [row.text for row in self.rows])
        self.assertEqual([e['marker'] for e in evidence], [f'[S{i}]' for i in range(1, 6)])

    def test_invalid_output_never_persists_as_tier1_and_recovers_with_technical_reason(self):
        """Strict rejection remains intact; a separately generated Tier 2 answer may be saved."""
        text = 'def inc() {\n    value = value + 1\n}\nFirst. Middle. Last.'
        self.rows[0].text = text
        self.rows[0].save(update_fields=['text'])
        invalid = (
            (payload(quote='def inc() {\nvalue = value + 1\n}'), 'INVALID_CITATION'),
            (payload(quote='First. Last.'), 'INVALID_CITATION'),
            (payload(quote='A reconstructed explanation.'), 'INVALID_CITATION'),
            (payload('Invented reference. [S6]', marker='[S6]', quote=text), 'INVALID_CITATION'),
            ({'supported': True, 'answer': 'Missing citations.'}, 'INVALID_RESPONSE'),
        )
        for index, (value, code) in enumerate(invalid):
            with self.subTest(code=code, value=value):
                response, conversation, _, grounded, external = self.ask(
                    'Explain the example.', value, authenticated=True)
                self.assertEqual(response.result.status, FallbackStatus.SUCCESS)
                reason = FallbackReason.CITATION_VALIDATION_FAILURE if code == 'INVALID_CITATION' else FallbackReason.RESPONSE_VALIDATION_FAILURE
                self.assertEqual(response.result.fallback_reason, reason)
                self.assertEqual(response.result.tier, 'TIER_2')
                self.assertEqual(grounded.generate.call_count, 2 if index < 3 else 1)
                external.generate.assert_called_once()
                self.assertEqual(conversation.messages.count(), 2)
                self.assertFalse(conversation.messages.filter(role=Message.Role.ASSISTANT, tier='TIER_1').exists())
        self.assertFalse(Citation.objects.exists())

    def test_generation_provider_failure_is_not_evidence_insufficiency(self):
        """Do not invoke Tier 2 or expose provider exception details after failed assessment."""
        grounded = Mock(generate=Mock(side_effect=RuntimeError('private provider detail')))
        response, _, _, _, external = self.ask('Explain filtering.', self.supported(), grounded=grounded)
        self.assertEqual(response.result.status, FallbackStatus.FAILURE)
        self.assertEqual(response.result.error_code, 'PROVIDER_FAILURE')
        self.assertIsNone(response.result.fallback_reason)
        self.assertEqual(response.result.message, FRIENDLY_ERROR)
        external.generate.assert_not_called()

    def test_stale_evidence_is_not_relabelled_as_insufficient(self):
        """Eligibility changes during generation invalidate a previously supported answer."""
        def change_status(prompt):
            """Simulate an administrator removing eligibility while the provider runs."""
            KnowledgeSource.objects.filter(pk=self.material.pk).update(status='PENDING_DELETION')
            return self.supported()

        response, _, _, _, external = self.ask(
            'Explain filtering.', self.supported(), grounded=Mock(generate=Mock(side_effect=change_status)))
        self.assertEqual(response.result.status, FallbackStatus.SUCCESS)
        self.assertEqual(response.result.fallback_reason, FallbackReason.SOURCE_VERIFICATION_FAILURE)
        self.assertEqual(response.result.tier, 'TIER_2')
        external.generate.assert_called_once()

    def test_citation_write_failure_rolls_back_assistant_without_external_retry(self):
        """Atomic encrypted persistence cannot leave an uncited answer or generate another."""
        with patch('qa.generation.service.Citation.objects.bulk_create',
                   side_effect=DatabaseError('private database detail')):
            response, conversation, _, _, external = self.ask(
                'Explain filtering.', self.supported(), authenticated=True)
        self.assertEqual(response.result.status, FallbackStatus.FAILURE)
        self.assertEqual(response.result.error_code, 'STORAGE_FAILURE')
        self.assertIsNone(response.result.fallback_reason)
        self.assertEqual(conversation.messages.count(), 1)
        self.assertFalse(Citation.objects.exists())
        external.generate.assert_not_called()

    def test_retrieval_failure_keeps_technical_reason(self):
        """Embedding failure bypasses support assessment and keeps the retrieval notice."""
        embed = embedding_provider()
        embed.embed_batch.side_effect = RuntimeError('private embedding detail')
        response, _, _, grounded, external = self.ask('Explain filtering.', self.supported(), embed=embed)
        self.assertEqual(response.result.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
        self.assertEqual(response.result.explanation, NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        grounded.generate.assert_not_called()
        external.generate.assert_called_once()

    def test_empty_corpus_remains_distinct_and_skips_embedding(self):
        """No source material needs neither a query embedding nor a grounded assessment."""
        KnowledgeSource.objects.all().delete()
        response, _, embed, grounded, external = self.ask('Explain filtering.', self.supported())
        self.assertEqual(response.result.fallback_reason, FallbackReason.EMPTY_CORPUS)
        self.assertEqual(response.result.explanation, NOTICES[FallbackReason.EMPTY_CORPUS])
        embed.embed_batch.assert_not_called()
        grounded.generate.assert_not_called()
        external.generate.assert_called_once()

    def test_guest_and_student_share_policy_and_student_persists_exactly_once(self):
        """The same evidence/prompt governs both audiences; only students write encrypted turns."""
        for value in (self.supported(), {'supported': False, 'answer': 'Part missing.', 'citations': []}):
            with self.subTest(supported=value['supported']):
                before = (Conversation.objects.count(), Message.objects.count(), Citation.objects.count())
                guest, _, _, guest_model, _ = self.ask('Explain filtering.', value)
                self.assertEqual(before, (Conversation.objects.count(), Message.objects.count(),
                                          Citation.objects.count()))
                student, conversation, embed, student_model, external = self.ask(
                    'Explain filtering.', value, authenticated=True)
                self.assertEqual(guest.result.tier, student.result.tier)
                self.assertEqual(guest.result.citations, student.result.citations)
                self.assertEqual(guest_model.generate.call_args.args[0], student_model.generate.call_args.args[0])
                self.assertEqual(getattr(guest.result, 'fallback_reason', None),
                                 getattr(student.result, 'fallback_reason', None))
                turns = list(conversation.messages.order_by('sequence'))
                self.assertEqual([turn.role for turn in turns], [Message.Role.STUDENT, Message.Role.ASSISTANT])
                self.assertEqual(message_content(turns[0]), 'Explain filtering.')
                self.assertEqual(message_content(turns[1]), student.result.answer)
                self.assertNotIn(b'Explain filtering.', bytes(turns[0].content_ciphertext))
                self.assertNotIn(student.result.answer.encode(), bytes(turns[1].content_ciphertext))
                self.assertEqual(turns[1].tier, student.result.tier)
                self.assertEqual(turns[1].fallback_reason,
                                 '' if value['supported'] else FallbackReason.INSUFFICIENT_EVIDENCE)
                self.assertEqual(turns[1].citations.count(), 1 if value['supported'] else 0)
                retry = answer_question(
                    'Explain filtering.', user=self.student, conversation_id=conversation.pk,
                    student_message_id=student.student_message_id, embedding_provider=embed,
                    tier1_provider=student_model, tier2_provider=external)
                self.assertEqual(retry.result.status, FallbackStatus.FAILURE)
                self.assertEqual(retry.result.error_code, 'STALE_CONVERSATION')
                self.assertEqual(conversation.messages.count(), 2)
                embed.embed_batch.assert_called_once()
                student_model.generate.assert_called_once()
                if value['supported']:
                    external.generate.assert_not_called()
                else:
                    external.generate.assert_called_once()
