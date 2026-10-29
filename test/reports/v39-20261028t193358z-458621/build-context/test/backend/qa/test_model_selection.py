"""Runtime model choice, permissions, audit and real service paths with mocked SDK transport."""
import json
from contextvars import Context
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Message
from chat.services import create_conversation
from qa.diagnostics import answer_diagnostics
from qa.generation.common import GenerationError
from qa.generation.openai_provider import OpenAITier1Provider
from qa.fallback.openai_provider import OpenAITier2Provider
from qa.model_selection import (APPROVED_IDS, begin_generation_request, change_generation_model,
                              configuration_response, end_generation_request, generation_model)
from qa.models import GenerationConfiguration, GenerationModelChange
from qa.multiturn import answer_question
from .test_generation import QUESTION, TEXT, payload
from .test_retrieval import chunk, source, provider as embedding_provider

PATH = '/api/qa/admin/model-configuration/'


@override_settings(OPENAI_CHAT_MODEL='gpt-6-luna', OPENAI_API_KEY='synthetic-only',
                   CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class GenerationModelSelectionTests(TestCase):
    def setUp(self):
        self.administrator = get_user_model().objects.create_user('model-admin@example.com', is_staff=True)
        self.student = get_user_model().objects.create_user('model-student@example.com')
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.administrator)

    def save(self, body=None):
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        return self.client.patch(PATH, body if body is not None else {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-6-sol', 'confirm': True}, format='json', HTTP_X_CSRFTOKEN=token)

    def test_environment_default_read_only_and_shared_by_both_adapters(self):
        response = self.client.get(PATH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['tier_1_model_id'], 'gpt-6-luna')
        self.assertEqual(response.json()['source'], 'environment')
        self.assertFalse(GenerationConfiguration.objects.exists())
        self.assertTrue(all(option['tier_1'] and option['tier_2'] for option in response.json()['options']))
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-luna')
        self.assertEqual(OpenAITier2Provider().model, 'gpt-6-luna')
        self.assertNotIn('synthetic-only', str(response.content))

    def test_save_persists_across_fresh_client_and_provider_construction_with_audit(self):
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['source'], 'database')
        self.assertEqual(GenerationConfiguration.objects.get().model_id, 'gpt-6-sol')
        fresh = APIClient()
        fresh.force_login(self.administrator)
        self.assertEqual(fresh.get(PATH).json()['tier_1_model_id'], 'gpt-6-sol')
        with override_settings(OPENAI_CHAT_MODEL='gpt-6-astra'):
            self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
            self.assertEqual(OpenAITier2Provider().model, 'gpt-6-sol')
        audit = GenerationModelChange.objects.get(tier='TIER_1')
        self.assertEqual((audit.previous_model, audit.new_model), ('gpt-6-luna', 'gpt-6-sol'))
        self.assertEqual(audit.administrator_id, self.administrator.pk)
        self.assertEqual(audit.administrator_identifier, str(self.administrator.pk))
        self.assertIsNotNone(audit.changed_at)
        self.assertEqual(self.save().status_code, 200)
        self.assertEqual(GenerationModelChange.objects.count(), 2)

    def test_every_approved_model_can_be_saved_and_used_by_both_mocked_adapters(self):
        """All choices retain strict schemas and bounded output without live provider calls."""
        expected = {'gpt-5.4-nano', 'gpt-5.4-mini', 'gpt-6-luna',
                    'gpt-6-sol', 'gpt-6-astra', 'gpt-6.1-sol'}
        self.assertEqual(APPROVED_IDS, expected)
        self.assertEqual({option['id'] for option in self.client.get(PATH).json()['options']}, expected)
        for model_id in sorted(expected):
            with self.subTest(model=model_id):
                self.assertEqual(self.save({'tier_1_model_id': model_id, 'tier_2_model_id': model_id, 'confirm': True}).status_code, 200)
                for adapter in (OpenAITier1Provider, OpenAITier2Provider):
                    provider = adapter()
                    self.assertEqual(provider.model, model_id)
                    with patch('qa.generation.openai_provider.OpenAI') as sdk:
                        client = sdk.return_value.__enter__.return_value
                        client.responses.create.return_value = self.sdk_response({'answer': 'Synthetic answer.'})
                        prompt = SimpleNamespace(instructions='Synthetic instructions', input='Synthetic input',
                                                 schema={'type': 'object'})
                        provider.generate(prompt)
                        call = client.responses.create.call_args.kwargs
                        self.assertEqual(call['model'], model_id)
                        self.assertTrue(call['text']['format']['strict'])
                        self.assertFalse(call['store'])
                        self.assertEqual(call['max_output_tokens'], 4096)

    def test_reject_unapproved_models_missing_confirmation_and_injected_fields(self):
        for body in ({'tier_1_model_id': 'unapproved', 'confirm': True}, {'tier_1_model_id': 'gpt-6-sol'},
                     {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-6-sol', 'confirm': False},
                     {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-6-sol', 'confirm': True, 'api_key': 'injected'}):
            with self.subTest(body=body):
                self.assertEqual(self.save(body).status_code, 400)
        self.assertFalse(GenerationConfiguration.objects.exists())
        self.assertFalse(GenerationModelChange.objects.exists())

    def test_guest_student_disabled_staff_and_nonstaff_superuser_denied(self):
        for user in (None, self.student,
                     get_user_model().objects.create_user('disabled-model-admin@example.com', is_staff=True, is_active=False),
                     get_user_model().objects.create_user('nonstaff-model-super@example.com', is_superuser=True)):
            self.client.logout()
            if user is not None:
                self.client.force_login(user)
            self.assertEqual(self.client.get(PATH).status_code, 403)
            self.assertEqual(self.save().status_code, 403)
        self.assertFalse(GenerationConfiguration.objects.exists())

    def test_csrf_required_and_stale_role_rechecked(self):
        self.assertEqual(self.client.patch(PATH, {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-6-sol', 'confirm': True}, format='json').status_code, 403)
        get_user_model().objects.filter(pk=self.administrator.pk).update(is_staff=False)
        with self.assertRaises(PermissionDenied):
            change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-6-sol')

    def test_audit_failure_rolls_back_configuration(self):
        with patch('qa.model_selection.GenerationModelChange.objects.create', side_effect=DatabaseError('private database error')):
            response = self.save()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private database', str(response.content))
        self.assertFalse(GenerationConfiguration.objects.exists())
        self.assertFalse(GenerationModelChange.objects.exists())

    def test_singleton_database_constraint_and_safe_corrupt_override(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            GenerationConfiguration.objects.create(pk=2, model_id='gpt-6-sol')
        GenerationConfiguration.objects.create(pk=1, model_id='not-approved')
        self.assertIsNone(configuration_response()['tier_1_model_id'])
        with self.assertRaises(GenerationError) as caught:
            OpenAITier1Provider()
        self.assertEqual(caught.exception.code, 'CONFIGURATION')
        self.assertEqual(self.save().status_code, 200)

    #Final — Chapter 5 §5.4: generation-model snapshots remain request-local
    def test_request_snapshot_and_context_isolation(self):
        with self.assertNumQueries(1):
            token = begin_generation_request()
        try:
            change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-6-sol')
            self.assertEqual(generation_model(), 'gpt-6-luna')
            self.assertEqual(Context().run(generation_model), 'gpt-6-sol')
            self.assertEqual(OpenAITier1Provider().model, 'gpt-6-luna')
            self.assertEqual(OpenAITier2Provider().model, 'gpt-6-luna')
        finally:
            end_generation_request(token)
        self.assertEqual(generation_model(), 'gpt-6-sol')

    def test_each_tier_changes_independently_and_unchanged_tier_is_not_reaudited(self):
        response = self.save({'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-5.4-nano', 'confirm': True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-nano')
        self.assertEqual(self.save({'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-5.4-mini', 'confirm': True}).status_code, 200)
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-mini')
        self.assertEqual(GenerationModelChange.objects.filter(tier='TIER_1').count(), 1)
        self.assertEqual(GenerationModelChange.objects.filter(tier='TIER_2').count(), 2)
        for body in ({'tier_1_model_id': 'gpt-6-sol', 'confirm': True},
                     {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'unknown', 'confirm': True}):
            self.assertEqual(self.save(body).status_code, 400)
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-mini')

    def test_invalid_unused_tier_does_not_block_valid_generation_tier(self):
        GenerationConfiguration.objects.create(model_id='gpt-6-sol', tier_2_model_id='unknown')
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
        with self.assertRaises(GenerationError):
            OpenAITier2Provider()

    def sdk_response(self, value):
        return SimpleNamespace(status='completed', output_text=json.dumps(value), output=[
            SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])

    def test_both_tier1_attempts_freeze_model_even_when_admin_changes_during_generation(self):
        chunk(source(), text=TEXT)
        conversation = create_conversation(self.student)
        calls = []
        def generate(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-6-sol')
                return self.sdk_response(payload(quote='Not an exact quotation.'))
            return self.sdk_response(payload())
        with patch('qa.generation.openai_provider.OpenAI') as sdk, answer_diagnostics() as trace:
            sdk.return_value.__enter__.return_value.responses.create.side_effect = generate
            result = answer_question(QUESTION, user=self.student, conversation_id=conversation.pk, embedding_provider=embedding_provider())
        self.assertEqual(result.result.tier, 'TIER_1')
        self.assertEqual(trace.model_id, 'gpt-6-luna')
        self.assertEqual([call['model'] for call in calls], ['gpt-6-luna', 'gpt-6-luna'])
        self.assertEqual(calls[0]['input'], calls[1]['input'])
        self.assertTrue(all(call['text']['format']['strict'] for call in calls))
        self.assertEqual(conversation.messages.count(), 2)
        answer = conversation.messages.get(role=Message.Role.ASSISTANT)
        self.assertEqual(message_content(answer), payload()['answer'])
        self.assertNotIn(payload()['answer'].encode(), bytes(answer.content_ciphertext))
        self.assertEqual(Citation.objects.filter(message=answer).count(), 1)
        with patch('qa.generation.openai_provider.OpenAI') as sdk:
            client = sdk.return_value.__enter__.return_value
            client.responses.create.return_value = self.sdk_response(payload())
            next_answer = answer_question(QUESTION, embedding_provider=embedding_provider())
            self.assertEqual(next_answer.result.tier, 'TIER_1')
            self.assertEqual(client.responses.create.call_args.kwargs['model'], 'gpt-6-sol')

    def test_tier1_insufficient_then_tier2_uses_original_snapshot(self):
        chunk(source(), text=TEXT)
        change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-5.4-nano')
        calls = []
        def generate(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                change_generation_model(self.administrator, 'gpt-6-astra', 'gpt-6-astra')
                return self.sdk_response({'supported': False, 'answer': '', 'citations': []})
            return self.sdk_response({'answer': 'Synthetic external explanation.'})
        with patch('qa.generation.openai_provider.OpenAI') as sdk, answer_diagnostics() as trace:
            sdk.return_value.__enter__.return_value.responses.create.side_effect = generate
            response = answer_question(QUESTION, embedding_provider=embedding_provider())
        self.assertEqual(response.result.tier, 'TIER_2')
        self.assertEqual(str(response.result.fallback_reason), 'INSUFFICIENT_EVIDENCE')
        self.assertEqual([call['model'] for call in calls], ['gpt-6-sol', 'gpt-5.4-nano'])
        self.assertEqual(trace.tier_1_model_id, 'gpt-6-sol')
        self.assertEqual(trace.tier_2_model_id, 'gpt-5.4-nano')
        self.assertEqual(response.result.citations, ())
        self.assertEqual(generation_model(), 'gpt-6-astra')

    def test_tier2_new_request_uses_persisted_model_and_same_safe_parameters(self):
        change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-6-astra')
        with patch('qa.generation.openai_provider.OpenAI') as sdk:
            client = sdk.return_value.__enter__.return_value
            client.responses.create.return_value = self.sdk_response({'answer': 'Synthetic external answer.'})
            response = answer_question(QUESTION, embedding_provider=embedding_provider())
        self.assertEqual(response.result.tier, 'TIER_2')
        call = client.responses.create.call_args.kwargs
        self.assertEqual(call['model'], 'gpt-6-astra')
        self.assertEqual(call['text']['format']['name'], 'external_answer')
        self.assertTrue(call['text']['format']['strict'])
        self.assertFalse(call['store'])
        self.assertNotIn('tools', call)

    def test_config_database_failure_and_provider_failure_are_controlled_and_scope_resets(self):
        with patch('qa.model_selection.read_selection', side_effect=DatabaseError('private detail')):
            result = answer_question(QUESTION)
        self.assertEqual(result.result.error_code, 'DATABASE_FAILURE')
        with patch('qa.generation.openai_provider.OpenAI', side_effect=RuntimeError('private provider detail')):
            result = answer_question(QUESTION, embedding_provider=embedding_provider())
        self.assertEqual(result.result.error_code, 'PROVIDER_FAILURE')
        self.assertEqual(generation_model(), 'gpt-6-luna')

    def test_missing_or_unapproved_environment_fails_without_openai_call(self):
        for model in ('', 'unknown'):
            with override_settings(OPENAI_CHAT_MODEL=model), patch('qa.generation.openai_provider.OpenAI') as sdk:
                result = answer_question(QUESTION, embedding_provider=embedding_provider())
                self.assertEqual(result.result.error_code, 'CONFIGURATION')
                sdk.assert_not_called()

    def test_model_change_audit_survives_administrator_deletion(self):
        change_generation_model(self.administrator, 'gpt-6-sol', 'gpt-6-sol')
        identifier = str(self.administrator.pk)
        self.administrator.delete()
        audit = GenerationModelChange.objects.get(tier='TIER_1')
        self.assertIsNone(audit.administrator_id)
        self.assertEqual(audit.administrator_identifier, identifier)
        self.assertEqual(audit.new_model, 'gpt-6-sol')

    def test_diagnostics_record_model_without_answer_or_credentials(self):
        with patch('qa.generation.openai_provider.OpenAI') as sdk, self.assertLogs('qa.diagnostics', level='INFO') as logs:
            sdk.return_value.__enter__.return_value.responses.create.return_value = self.sdk_response({'answer': 'Synthetic private answer.'})
            with answer_diagnostics() as trace:
                response = answer_question(QUESTION, embedding_provider=embedding_provider())
                trace.report(response.result)
        record = json.loads(logs.records[0].getMessage())
        self.assertEqual(record['model_id'], 'gpt-6-luna')
        self.assertEqual(record['event'], 'qa_answer_complete')
        self.assertNotIn(QUESTION, logs.output[0])
        self.assertNotIn('Synthetic private answer.', logs.output[0])
        self.assertNotIn('synthetic-only', logs.output[0])


@override_settings(OPENAI_CHAT_MODEL='gpt-6-luna', OPENAI_API_KEY='synthetic-only', CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class GenerationConfigurationMigrationTests(TransactionTestCase):
    def test_split_migration_copies_shared_override_and_preserves_legacy_audit(self):
        final_targets = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            executor = MigrationExecutor(connection)
            executor.migrate([('qa', '0001_generation_configuration')])
            old = executor.loader.project_state([('qa', '0001_generation_configuration')]).apps
            old.get_model('qa', 'GenerationConfiguration').objects.create(model_id='gpt-6-astra')
            old.get_model('qa', 'GenerationModelChange').objects.create(
                previous_model='gpt-6-luna', new_model='gpt-6-astra', administrator_identifier='synthetic')
            MigrationExecutor(connection).migrate(final_targets)
            self.assertEqual(OpenAITier1Provider().model, 'gpt-6-astra')
            self.assertEqual(OpenAITier2Provider().model, 'gpt-6-astra')
            self.assertEqual(GenerationModelChange.objects.get().tier, 'SHARED')
        finally:
            MigrationExecutor(connection).migrate(final_targets)

    def test_new_tables_preserve_existing_chats_and_leave_environment_default(self):
        """Reverse/reapply only the new migration in the disposable test database."""
        owner = get_user_model().objects.create_user('model-migration@example.com')
        chat = create_conversation(owner)
        original = bytes(chat.title_ciphertext)
        final_targets = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            MigrationExecutor(connection).migrate([('qa', None)])
            self.assertEqual(bytes(type(chat).objects.get(pk=chat.pk).title_ciphertext), original)
            MigrationExecutor(connection).migrate(final_targets)
            self.assertFalse(GenerationConfiguration.objects.exists())
            self.assertFalse(GenerationModelChange.objects.exists())
            self.assertEqual(generation_model(), 'gpt-6-luna')
            self.assertEqual(bytes(type(chat).objects.get(pk=chat.pk).title_ciphertext), original)
        finally:
            MigrationExecutor(connection).migrate(final_targets)
