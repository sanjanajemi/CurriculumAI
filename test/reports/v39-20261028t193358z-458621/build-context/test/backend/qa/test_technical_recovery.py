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
from .test_generation import TEXT, QUESTION, payload
from .test_retrieval import source, chunk, provider as embedding_provider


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

    def test_citation_failures_recover_without_regeneration_or_guest_persistence(self):
        duplicate = payload()
        duplicate['citations'] *= 2
        cases = [payload('Unknown [S99]'), duplicate, {**payload(), 'citations': []},
                 payload(quote=''), payload(quote=None), {**payload(), 'citations': ['Invalid citation structure']}]
        for value in cases:
            with self.subTest(value=value):
                self.embed.reset_mock(); self.grounded.reset_mock(); self.external.reset_mock()
                self.grounded.generate.return_value = value
                self.assert_recovered(self.ask(), FallbackReason.CITATION_VALIDATION_FAILURE)
                self.grounded.generate.assert_called_once()
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())

    def test_malformed_structure_empty_answer_and_invalid_citation_shape_recover(self):
        for value in (None, {'answer': 'Missing contract'}, {**payload(), 'supported': 'true'}, payload('')):
            with self.subTest(value=value):
                self.embed.reset_mock(); self.grounded.reset_mock(); self.external.reset_mock()
                self.grounded.generate.return_value = value
                self.assert_recovered(self.ask(), FallbackReason.RESPONSE_VALIDATION_FAILURE)
                self.grounded.generate.assert_called_once()

    def test_explicit_insufficiency_remains_evidence_based(self):
        self.grounded.generate.return_value = {'supported': False, 'answer': '', 'citations': []}
        with answer_diagnostics() as trace:
            self.assert_recovered(self.ask(), FallbackReason.INSUFFICIENT_EVIDENCE)
        self.assertEqual(trace.fallback_category, 'EVIDENCE_BASED')
        self.assertFalse(trace.technical_fallback_initiated)

    def test_valid_quotation_repair_stays_tier1_and_invalid_repairs_keep_citation_reason(self):
        bad = payload(quote='Not a contiguous quotation')
        self.grounded.generate.side_effect = [bad, payload()]
        self.assertEqual(self.ask().result.tier, 'TIER_1')
        self.assertEqual(self.grounded.generate.call_count, 2)
        self.external.generate.assert_not_called()
        for repair in (bad, {'supported': False, 'answer': '', 'citations': []},
                       {'answer': 'Malformed repair'}, payload(''), payload('Unknown [S99]'),
                       GenerationError('INVALID_RESPONSE')):
            with self.subTest(repair=repair):
                self.embed.reset_mock(); self.grounded.reset_mock(); self.external.reset_mock()
                self.grounded.generate.side_effect = [bad, repair]
                with answer_diagnostics() as trace:
                    self.assert_recovered(self.ask(), FallbackReason.CITATION_VALIDATION_FAILURE)
                self.assertTrue(trace.citation_regeneration_attempted)
                self.assertFalse(trace.citation_regeneration_succeeded)
                self.assertEqual(self.grounded.generate.call_count, 2)

    #Final — Chapter 5 §5.5: source-verification recovery retains bounded context and rolls back rejected output
    def test_stale_sources_recover_after_transaction_with_original_bounded_context(self):
        chat = create_conversation(self.user)
        append_student_message(self.user, chat.pk, 'Explain matching.')
        append_assistant_message(self.user, chat.pk, 'Earlier discussion.', tier='TIER_1')
        def invalidate(prompt):
            KnowledgeSource.objects.filter(pk=self.row.source_id).update(status='PENDING_DELETION')
            return payload()
        self.grounded.generate.side_effect = invalidate
        def external(prompt):
            self.assertFalse(connection.needs_rollback)
            self.assertEqual(chat.messages.filter(role='ASSISTANT').count(), 1)
            self.assertFalse(Citation.objects.exists())
            self.assertIn('conversation_context', json.loads(prompt.input))
            self.assertNotIn(payload()['answer'], prompt.input)
            return {'answer': 'A general programming explanation.'}
        self.external.generate.side_effect = external
        self.assert_recovered(self.ask(user=self.user, conversation_id=chat.pk), FallbackReason.SOURCE_VERIFICATION_FAILURE)
        self.assertEqual(chat.messages.count(), 4)

    def test_final_source_query_failure_is_controlled_and_does_not_recover(self):
        calls = 0
        def load(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise DatabaseError('Synthetic private database failure')
            return _load_evidence(*args, **kwargs)
        with patch('qa.generation.service._load_evidence', side_effect=load):
            result = self.ask().result
        self.assertEqual(result.error_code, 'STORAGE_FAILURE')
        self.external.generate.assert_not_called()

    #Final — Chapter 5 §5.5: protected failures cannot trigger inappropriate fallback
    def test_security_provider_and_integrity_failures_never_trigger_recovery(self):
        decision = route_question(QUESTION, provider=self.embed)
        for code in ('ACCESS_DENIED', 'STALE_CONVERSATION', 'PROVIDER_REFUSAL', 'PROVIDER_FAILURE',
                     'DATABASE_FAILURE', 'STORAGE_FAILURE', 'ENCRYPTION_FAILURE',
                     'INVALID_CONTEXT', 'CONFIGURATION', 'INVALID_EVIDENCE'):
            with self.subTest(code=code), patch('qa.answers.generate_tier1', side_effect=GenerationError(code)):
                result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
                self.assertEqual(result.status, FallbackStatus.FAILURE)
                self.assertIsNone(result.fallback_reason)
        self.external.generate.assert_not_called()

    def test_broken_transaction_blocks_technical_recovery(self):
        decision = route_question(QUESTION, provider=self.embed)
        with patch('qa.answers.generate_tier1', side_effect=GenerationError('INVALID_CITATION')), \
                patch.object(connection, 'needs_rollback', True):
            result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
        self.assertEqual(result.error_code, 'DATABASE_FAILURE')
        self.external.generate.assert_not_called()

    def test_retrieval_failure_has_its_own_diagnostic_category(self):
        decision = replace(route_question(QUESTION, provider=self.embed), tier=2,
                           outcome=RoutingOutcome.TIER_2_RETRIEVAL_FAILURE,
                           fallback_reason=FallbackReason.RETRIEVAL_FAILURE,
                           retrieval_status=RetrievalStatus.DATABASE_FAILURE, evidence=())
        with answer_diagnostics() as trace, self.assertLogs('qa.diagnostics', level='INFO') as logs:
            result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
            trace.report(result)
        record = json.loads(logs.records[0].getMessage())
        self.assertEqual(record['fallback_category'], 'RETRIEVAL_FAILURE')
        self.assertEqual(record['outcome'], 'RETRIEVAL_FALLBACK_SUCCESS')
        self.assertFalse(record['technical_fallback_initiated'])

    def test_provider_failure_or_refusal_during_quotation_repair_does_not_recover(self):
        for code in ('PROVIDER_FAILURE', 'PROVIDER_REFUSAL'):
            with self.subTest(code=code):
                self.grounded.generate.side_effect = [payload(quote='Not contiguous'), GenerationError(code)]
                self.assertEqual(self.ask().result.error_code, code)
        self.external.generate.assert_not_called()

    def test_lost_conversation_access_blocks_external_generation(self):
        chat = create_conversation(self.user)
        def revoke(prompt):
            get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
            return payload('Invalid [S99]')
        self.grounded.generate.side_effect = revoke
        result = self.ask(user=self.user, conversation_id=chat.pk).result
        self.assertEqual(result.error_code, 'ACCESS_DENIED')
        self.external.generate.assert_not_called()
        self.assertEqual(chat.messages.count(), 1)

    def test_encrypted_fallback_saved_once_and_stale_retry_cannot_duplicate(self):
        chat = create_conversation(self.user)
        self.grounded.generate.return_value = payload('Invalid [S99]')
        response = self.ask(user=self.user, conversation_id=chat.pk)
        self.assert_recovered(response, FallbackReason.CITATION_VALIDATION_FAILURE)
        saved = chat.messages.get(role='ASSISTANT')
        self.assertEqual(saved.fallback_reason, 'CITATION_VALIDATION_FAILURE')
        self.assertEqual(message_content(saved), response.result.answer)
        self.assertNotIn(response.result.answer.encode(), bytes(saved.content_ciphertext))
        self.assertFalse(saved.citations.exists())
        retry = self.ask(user=self.user, conversation_id=chat.pk, student_message_id=response.student_message_id)
        self.assertEqual(retry.result.error_code, 'STALE_CONVERSATION')
        self.assertEqual(chat.messages.count(), 2)
        self.external.generate.assert_called_once()

    def test_tier2_failure_retains_technical_reason_without_fallback_loops(self):
        chat = create_conversation(self.user)
        self.grounded.generate.return_value = payload('Invalid [S99]')
        self.external.generate.side_effect = GenerationError('PROVIDER_FAILURE')
        with answer_diagnostics() as trace:
            result = self.ask(user=self.user, conversation_id=chat.pk).result
        self.assertEqual(result.error_code, 'PROVIDER_FAILURE')
        self.assertEqual(result.fallback_reason, FallbackReason.CITATION_VALIDATION_FAILURE)
        self.assertEqual(trace.tier_1_failure_code, 'INVALID_CITATION')
        self.assertEqual(trace.tier_2_status, 'FAILURE')
        self.assertEqual(chat.messages.count(), 1)
        self.grounded.generate.assert_called_once()
        self.external.generate.assert_called_once()

    def test_tier2_persistence_failure_cannot_report_success(self):
        chat = create_conversation(self.user)
        self.grounded.generate.return_value = payload('Invalid [S99]')
        with patch('qa.fallback.service.append_assistant_message', side_effect=DatabaseError('Synthetic failure')):
            result = self.ask(user=self.user, conversation_id=chat.pk).result
        self.assertEqual(result.error_code, 'STORAGE_FAILURE')
        self.assertEqual(result.fallback_reason, FallbackReason.CITATION_VALIDATION_FAILURE)
        self.assertEqual(chat.messages.count(), 1)

    def test_http_recovery_notice_and_private_content_free_diagnostics(self):
        self.grounded.generate.return_value = payload('Invalid [S99]')
        client = APIClient(enforce_csrf_checks=True)
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        with patch('qa.views.answer_question', side_effect=lambda **kw: self.ask(**{k: v for k, v in kw.items() if k != 'question'})), \
                self.assertLogs('qa.diagnostics', level='WARNING') as logs:
            response = client.post('/api/qa/answer/', {'question': QUESTION}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['fallback_reason'], 'CITATION_VALIDATION_FAILURE')
        self.assertEqual(response.json()['notice'], NOTICES[FallbackReason.CITATION_VALIDATION_FAILURE])
        self.assertEqual(response.json()['citations'], [])
        record = json.loads(logs.records[0].getMessage())
        self.assertEqual(record['outcome'], 'TECHNICAL_FALLBACK_SUCCESS')
        self.assertEqual(record['tier_1_failure_stage'], 'CITATION_MARKERS')
        self.assertEqual(record['tier_2_status'], 'SUCCESS')
        self.assertIsNone(record['error_code'])
        for private in (QUESTION, TEXT, payload('Invalid [S99]')['answer'], self.user.email):
            self.assertNotIn(private, logs.output[0])

    def test_forged_technical_decision_rejected_before_generation(self):
        decision = replace(route_question(QUESTION, provider=self.embed), tier=2,
                           outcome=RoutingOutcome.TIER_2_SOURCE_VERIFICATION_FAILURE,
                           fallback_reason=FallbackReason.SOURCE_VERIFICATION_FAILURE,
                           evidence=(), failure_code='DATABASE_FAILURE')
        result = generate_tier2(QUESTION, decision, provider=self.external)
        self.assertEqual(result.error_code, 'INVALID_ROUTING_DECISION')
        raw_status = replace(decision, retrieval_status='SUCCESS', failure_code='STALE_EVIDENCE')
        self.assertEqual(generate_tier2(QUESTION, raw_status, provider=self.external).error_code, 'INVALID_ROUTING_DECISION')
        self.external.generate.assert_not_called()

    @override_settings(OPENAI_API_KEY='synthetic-only')
    def test_real_sdk_adapter_uses_separate_models_for_malformed_reply_recovery(self):
        GenerationConfiguration.objects.create(model_id='gpt-5.4-mini', tier_2_model_id='gpt-5.4-nano')
        def response(text):
            return SimpleNamespace(status='completed', output_text=text,
                                   output=[SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])
        with patch('qa.generation.openai_provider.OpenAI') as sdk:
            transport = sdk.return_value.__enter__.return_value.responses.create
            transport.side_effect = [response('Malformed JSON'), response(json.dumps({'answer': 'General explanation.'}))]
            result = answer_question(QUESTION, embedding_provider=self.embed).result
        self.assertEqual(result.fallback_reason, FallbackReason.RESPONSE_VALIDATION_FAILURE)
        self.assertEqual([call.kwargs['model'] for call in transport.call_args_list], ['gpt-5.4-mini', 'gpt-5.4-nano'])
        self.assertEqual(transport.call_count, 2)

    @override_settings(OPENAI_API_KEY='synthetic-only')
    def test_incomplete_refusals_and_content_filter_never_recover(self):
        for output, details in (([SimpleNamespace(type='message', content=[SimpleNamespace(type='refusal')])], None),
                                ([], SimpleNamespace(reason='content_filter'))):
            with self.subTest(details=details), patch('qa.generation.openai_provider.OpenAI') as sdk:
                sdk.return_value.__enter__.return_value.responses.create.return_value = SimpleNamespace(
                    status='incomplete', output=output, incomplete_details=details, output_text='')
                result = answer_question(QUESTION, embedding_provider=self.embed, tier2_provider=self.external).result
                self.assertEqual(result.error_code, 'PROVIDER_REFUSAL')
        self.external.generate.assert_not_called()


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class TechnicalRecoveryMigrationTests(TransactionTestCase):
    def test_existing_ciphertext_survives_constraint_extension_and_new_reasons_are_enforced(self):
        targets = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            MigrationExecutor(connection).migrate([('chat', '0004_conversation_archived_at')])
            user = get_user_model().objects.create_user('migration-recovery@example.com')
            chat = create_conversation(user)
            old = append_student_message(user, chat.pk, QUESTION)
            encrypted = bytes(old.content_ciphertext)
            MigrationExecutor(connection).migrate(targets)
            self.assertEqual(bytes(Message.objects.get(pk=old.pk).content_ciphertext), encrypted)
            for reason in ('CITATION_VALIDATION_FAILURE', 'RESPONSE_VALIDATION_FAILURE', 'SOURCE_VERIFICATION_FAILURE'):
                message = append_assistant_message(user, chat.pk, 'General explanation.', tier='TIER_2', fallback_reason=reason)
                self.assertEqual(message.fallback_reason, reason)
            with self.assertRaises(IntegrityError), transaction.atomic():
                Message.objects.filter(pk=old.pk).update(fallback_reason='CITATION_VALIDATION_FAILURE')
            with self.assertRaises(IntegrityError), transaction.atomic():
                Message.objects.filter(pk=message.pk).update(fallback_reason='UNAPPROVED_REASON')
        finally:
            MigrationExecutor(connection).migrate(targets)
