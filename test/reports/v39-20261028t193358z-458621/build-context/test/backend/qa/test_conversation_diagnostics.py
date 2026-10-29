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
from .test_retrieval import chunk, provider, source, vector


QUESTION = 'Give me example of Scala data types in a bullet format'
PREVIOUS = 'What is the difference between val and var in Scala?'
TEXT = 'Scala data types include Int for whole numbers and String for text.'
ANSWER = '- Int represents whole numbers. [S1]\n- String represents text. [S1]'


def valid_payload():
    """Repeated inline references deliberately share one valid citation entry."""
    return {'supported': True, 'answer': ANSWER,
            'citations': [{'marker': '[S1]', 'quote': TEXT}]}


class DiagnosticIsolationTests(SimpleTestCase):
    def test_request_isolation_and_no_raw_error_values(self):
        with self.assertLogs('qa.diagnostics', level='WARNING') as logs:
            with answer_diagnostics() as outer:
                stage('PROVIDER_REQUEST', tier='TIER_1')
                with answer_diagnostics() as inner:
                    stage('CONTEXT_LOADING')
                    inner.report(failure('INVALID_CONTEXT'))
                capture_error('secret-api-key-and-question')
                outer.report(failure('GENERATION_FAILURE'))
        entries = [json.loads(record.getMessage()) for record in logs.records]
        self.assertNotEqual(entries[0]['request_id'], entries[1]['request_id'])
        self.assertEqual(entries[1]['stage'], 'PROVIDER_REQUEST')
        self.assertEqual(entries[1]['error_code'], 'GENERATION_FAILURE')
        self.assertNotIn('secret-', ''.join(logs.output))
        with answer_diagnostics() as clean:
            self.assertEqual(clean.stage, 'PREPARATION')
            self.assertIsNone(clean.error_code)

    def test_unexpected_exception_is_logged_without_traceback_and_scope_is_reset(self):
        with self.assertLogs('qa.diagnostics', level='WARNING') as logs:
            with self.assertRaises(RuntimeError), answer_diagnostics():
                stage('CONTEXT_LOADING')
                raise RuntimeError('private-provider-details')
        self.assertNotIn('private-', ''.join(logs.output))
        self.assertIsNone(logs.records[0].exc_info)
        with answer_diagnostics() as clean:
            self.assertEqual(clean.stage, 'PREPARATION')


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

    def test_identical_question_new_and_existing_use_same_query_evidence_and_valid_bullets(self):
        prompts = []
        for chat in (create_conversation(self.user), self.existing_chat()):
            result = self.ask(chat.pk)
            self.assertEqual(result.result.tier, 'TIER_1')
            self.assertFalse(result.retrieval_context_used)
            self.assertEqual(self.embedding.embed_batch.call_args.args[0], [QUESTION])
            prompts.append(json.loads(self.grounded.generate.call_args.args[0].input))
            message = Message.objects.get(pk=result.result.assistant_message_id)
            self.assertEqual(message_content(message), ANSWER)
            self.assertNotIn(ANSWER.encode(), bytes(message.content_ciphertext))
            self.assertEqual(Citation.objects.filter(message=message).count(), 1)
        self.assertEqual(prompts[0]['evidence'], prompts[1]['evidence'])
        self.assertNotIn('conversation_context', prompts[0])
        self.assertEqual([t['role'] for t in prompts[1]['conversation_context']], ['user', 'assistant'])
        self.assertEqual(prompts[1]['question'], QUESTION)
        self.assertNotIn('S99', json.dumps(prompts[1]['evidence']))
        self.external.generate.assert_not_called()

    def test_genuine_follow_up_augments_only_student_query(self):
        result = self.ask(self.existing_chat().pk, 'Explain that more simply.')
        query = self.embedding.embed_batch.call_args.args[0][0]
        self.assertTrue(result.retrieval_context_used)
        self.assertTrue(query.startswith('Explain that more simply.'))
        self.assertIn(PREVIOUS, query)
        self.assertNotIn('S99', query)

    def test_explicit_insufficient_support_uses_tier2_with_same_context(self):
        self.grounded.generate.return_value = {'supported': False, 'answer': '', 'citations': []}
        result = self.ask(self.existing_chat().pk)
        self.assertEqual(result.result.tier, 'TIER_2')
        self.assertEqual(result.result.fallback_reason, 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(result.result.citations, ())
        data = json.loads(self.external.generate.call_args.args[0].input)
        self.assertEqual(data['question'], QUESTION)
        self.assertIn('conversation_context', data)

    def test_repeated_failed_turn_retry_reuses_anchor_and_history_then_persists_once(self):
        chat = self.existing_chat()
        with self.assertLogs('qa.diagnostics', level='WARNING'), answer_diagnostics() as diagnostic:
            stale = self.ask(chat.pk, student_message_id=-1)
            diagnostic.report(stale.result)
        self.assertEqual(stale.result.error_code, 'STALE_CONVERSATION')
        self.assertTrue(diagnostic.retry_requested)
        self.grounded.generate.side_effect = GenerationError('PROVIDER_FAILURE')
        first = self.ask(chat.pk)
        second = self.ask(chat.pk, student_message_id=first.student_message_id)
        self.assertEqual(first.student_message_id, second.student_message_id)
        self.assertEqual(chat.messages.count(), 3)
        failed_prompt = json.loads(self.grounded.generate.call_args.args[0].input)
        self.assertNotIn(QUESTION, [t['content'] for t in failed_prompt['conversation_context']])
        self.grounded.generate.side_effect = None
        result = self.ask(chat.pk, student_message_id=first.student_message_id)
        self.assertEqual(result.result.tier, 'TIER_1')
        self.assertEqual(chat.messages.count(), 4)
        self.assertEqual(list(chat.messages.order_by('sequence').values_list('sequence', flat=True)), [0, 1, 2, 3])

    def test_unrelated_question_after_unanswered_turn_keeps_bounded_valid_history(self):
        chat = self.existing_chat()
        self.grounded.generate.side_effect = GenerationError('PROVIDER_FAILURE')
        self.ask(chat.pk, 'Explain Scala integers.')
        self.grounded.generate.side_effect = None
        result = self.ask(chat.pk)
        self.assertEqual(result.result.tier, 'TIER_1')
        data = json.loads(self.grounded.generate.call_args.args[0].input)
        self.assertEqual(len(data['conversation_context']), 3)
        self.assertEqual(data['conversation_context'][-1]['content'], 'Explain Scala integers.')
        self.assertEqual(self.embedding.embed_batch.call_args.args[0], [QUESTION])
        self.assertEqual(chat.messages.count(), 5)

    def test_provider_failure_logs_safe_stage_and_retrieval_success(self):
        self.grounded.generate.side_effect = RuntimeError('private-error')
        _, record = self.http_failure(self.existing_chat())
        self.assertEqual((record['stage'], record['error_code']), ('PROVIDER_REQUEST', 'PROVIDER_FAILURE'))
        self.assertEqual(record['attempted_tier'], 'TIER_1')
        self.assertTrue(record['retrieval_completed'])
        self.assertFalse(record['response_validation_failed'])
        self.assertTrue(record['persistence_involved'])  # The encrypted student turn was prepared.
        self.external.generate.assert_not_called()

    def test_validation_failures_log_specific_stages_without_weakening_rules(self):
        cases = []
        duplicate = valid_payload()
        duplicate['citations'] *= 2
        cases.append((duplicate, 'CITATION_DUPLICATE_MARKER', 'INVALID_CITATION'))
        quote = valid_payload()
        quote['citations'][0]['quote'] = 'A paraphrased quotation.'
        cases.append((quote, 'CITATION_EXACT_QUOTE', 'INVALID_CITATION'))
        unknown = valid_payload()
        unknown['answer'] += ' [S99]'
        cases.append((unknown, 'CITATION_MARKERS', 'INVALID_CITATION'))
        cases.append(({'answer': ANSWER}, 'RESPONSE_STRUCTURE', 'INVALID_RESPONSE'))
        for value, expected_stage, code in cases:
            with self.subTest(stage=expected_stage):
                self.grounded.generate.return_value = deepcopy(value)
                chat = self.existing_chat()
                _, record = self.http_failure(chat, expected_status=200)
                self.assertEqual((record['tier_1_failure_stage'], record['tier_1_failure_code']), (expected_stage, code))
                self.assertIsNone(record['error_code'])
                self.assertTrue(record['response_validation_failed'])
                self.assertEqual(chat.messages.count(), 4)
        self.assertEqual(self.external.generate.call_count, len(cases))

    def test_tier2_provider_failure_keeps_distinct_attempt_and_retrieval_status(self):
        self.grounded.generate.return_value = {'supported': False, 'answer': '', 'citations': []}
        self.external.generate.side_effect = GenerationError('PROVIDER_FAILURE')
        response, record = self.http_failure(self.existing_chat())
        self.assertEqual(record['attempted_tier'], 'TIER_2')
        self.assertEqual(record['error_code'], 'PROVIDER_FAILURE')
        self.assertEqual(record['retrieval_status'], 'SUCCESS')
        self.assertEqual(response.json()['fallback_reason'], 'INSUFFICIENT_EVIDENCE')

    def test_persistence_failure_rolls_back_assistant_and_logs_without_content(self):
        chat = self.existing_chat()
        with patch('qa.generation.service.Citation.objects.bulk_create', side_effect=DatabaseError('private-error')):
            _, record = self.http_failure(chat)
        self.assertEqual((record['stage'], record['error_code']), ('ASSISTANT_PERSISTENCE', 'STORAGE_FAILURE'))
        self.assertTrue(record['persistence_involved'])
        self.assertFalse(record['response_validation_failed'])
        self.assertEqual(chat.messages.count(), 3)
        self.assertEqual(Citation.objects.count(), 0)

    def bad_quote(self):
        """A known marker with a nonblank paraphrase qualifies for one regeneration."""
        value = valid_payload()
        value['citations'][0]['quote'] = 'Paraphrased evidence that is not present.'
        return value

    #Final — Chapter 5 §5.6: one valid quotation repair saves one encrypted turn pair
    def test_quote_regeneration_returns_http200_with_same_inputs_and_one_encrypted_pair(self):
        chat = self.existing_chat()
        self.grounded.generate.side_effect = [self.bad_quote(), valid_payload()]
        response, record = self.http_failure(chat, expected_status=200)
        self.assertEqual(response.json()['tier'], 'TIER_1')
        self.assertEqual(response.json()['answer'], ANSWER)
        self.assertEqual(record['event'], 'qa_citation_regeneration')
        self.assertTrue(record['citation_regeneration_attempted'])
        self.assertTrue(record['citation_regeneration_succeeded'])
        self.assertIsNone(record['error_code'])
        self.assertEqual(self.grounded.generate.call_count, 2)
        self.embedding.embed_batch.assert_called_once()
        original, regenerated = [call.args[0] for call in self.grounded.generate.call_args_list]
        self.assertEqual(original.input, regenerated.input)
        self.assertEqual(original.schema, regenerated.schema)
        self.assertTrue(regenerated.instructions.startswith(original.instructions))
        self.assertIn('one exact,', regenerated.instructions)
        self.assertNotIn(self.bad_quote()['citations'][0]['quote'], regenerated.input)
        self.assertEqual(chat.messages.count(), 4)
        self.assertEqual(Citation.objects.count(), 1)
        self.assertEqual(Conversation.objects.count(), 1)
        saved = chat.messages.order_by('-sequence').first()
        self.assertEqual(message_content(saved), ANSWER)
        self.assertNotIn(ANSWER.encode(), bytes(saved.content_ciphertext))
        self.external.generate.assert_not_called()

    #Final — Chapter 5 §5.6: quotation repair is bounded and exhausted repair saves only Tier 2
    def test_two_bad_quotes_stop_at_two_calls_and_save_only_tier2(self):
        chat = self.existing_chat()
        self.grounded.generate.side_effect = [self.bad_quote(), self.bad_quote(), valid_payload()]
        _, record = self.http_failure(chat, expected_status=200)
        self.assertEqual(record['tier_1_failure_code'], 'INVALID_CITATION')
        self.assertEqual(record['tier_1_failure_stage'], 'CITATION_EXACT_QUOTE')
        self.assertTrue(record['citation_regeneration_attempted'])
        self.assertFalse(record['citation_regeneration_succeeded'])
        self.assertEqual(self.grounded.generate.call_count, 2)
        self.assertEqual(chat.messages.count(), 4)
        self.assertEqual(Citation.objects.count(), 0)
        self.external.generate.assert_called_once()
        self.assertEqual(chat.messages.order_by('-sequence').first().tier, 'TIER_2')

    def test_initially_valid_quote_has_no_regeneration_or_extra_log(self):
        with self.assertNoLogs('qa.diagnostics', level='WARNING'), answer_diagnostics() as diagnostic:
            result = self.ask(self.existing_chat().pk)
            diagnostic.report(result.result)
        self.assertFalse(diagnostic.citation_regeneration_attempted)
        self.grounded.generate.assert_called_once()

    def test_guest_regeneration_keeps_history_and_answer_in_memory(self):
        self.grounded.generate.side_effect = [self.bad_quote(), valid_payload()]
        result = answer_question(QUESTION, guest_history=[{'role': 'user', 'content': PREVIOUS}],
                                 embedding_provider=self.embedding, tier1_provider=self.grounded,
                                 tier2_provider=self.external)
        self.assertEqual(result.result.tier, 'TIER_1')
        self.assertEqual(self.grounded.generate.call_count, 2)
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())

    def test_provider_failure_during_regeneration_returns_controlled_503(self):
        chat = self.existing_chat()
        self.grounded.generate.side_effect = [self.bad_quote(), GenerationError('PROVIDER_FAILURE')]
        _, record = self.http_failure(chat)
        self.assertEqual(record['error_code'], 'PROVIDER_FAILURE')
        self.assertEqual(record['stage'], 'PROVIDER_REQUEST')
        self.assertTrue(record['citation_regeneration_attempted'])
        self.assertFalse(record['citation_regeneration_succeeded'])
        self.assertEqual(chat.messages.count(), 3)
        self.assertEqual(Citation.objects.count(), 0)
        self.external.generate.assert_not_called()

    def test_other_validation_failures_do_not_regenerate(self):
        duplicate = valid_payload()
        duplicate['citations'] *= 2
        unknown = valid_payload()
        unknown['citations'][0]['marker'] = '[S99]'
        for value in (duplicate, unknown, {'answer': ANSWER},
                      {**valid_payload(), 'answer': ''},
                      *({**valid_payload(), 'citations': [{'marker': '[S1]', 'quote': quote}]}
                        for quote in ('', '   ', None, 123))):
            with self.subTest(payload=value):
                self.grounded.generate.reset_mock()
                self.grounded.generate.return_value = value
                self.assertEqual(self.ask(self.existing_chat().pk).result.tier, 'TIER_2')
                self.grounded.generate.assert_called_once()
        self.assertEqual(self.external.generate.call_count, 8)

    def test_regeneration_insufficient_support_retains_technical_citation_reason(self):
        self.grounded.generate.side_effect = [self.bad_quote(),
            {'supported': False, 'answer': '', 'citations': []}]
        response, record = self.http_failure(self.existing_chat(), expected_status=200)
        self.assertEqual(record['tier_1_failure_code'], 'INVALID_CITATION')
        self.assertFalse(record['citation_regeneration_succeeded'])
        self.assertEqual(response.json()['fallback_reason'], 'CITATION_VALIDATION_FAILURE')
        self.external.generate.assert_called_once()

    def test_regenerated_answer_still_requires_source_eligibility(self):
        def second_attempt(prompt):
            self.material.source.status = 'PENDING_DELETION'
            self.material.source.save(update_fields=['status'])
            return valid_payload()
        self.grounded.generate.side_effect = lambda prompt: (
            self.bad_quote() if self.grounded.generate.call_count == 1 else second_attempt(prompt))
        chat = self.existing_chat()
        _, record = self.http_failure(chat, expected_status=200)
        self.assertEqual(record['tier_1_failure_code'], 'STALE_EVIDENCE')
        self.assertFalse(record['citation_regeneration_succeeded'])
        self.assertEqual(chat.messages.count(), 4)
        self.assertEqual(Citation.objects.count(), 0)

    def test_database_failure_after_regeneration_does_not_save_partial_answer(self):
        self.grounded.generate.side_effect = [self.bad_quote(), valid_payload()]
        chat = self.existing_chat()
        with patch('qa.generation.service.Citation.objects.bulk_create', side_effect=DatabaseError('private-error')):
            _, record = self.http_failure(chat)
        self.assertEqual(record['error_code'], 'STORAGE_FAILURE')
        self.assertFalse(record['citation_regeneration_succeeded'])
        self.assertEqual(self.grounded.generate.call_count, 2)
        self.assertEqual(chat.messages.count(), 3)
        self.assertEqual(Citation.objects.count(), 0)
