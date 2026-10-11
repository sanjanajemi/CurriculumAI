"""Regression tests for the qa backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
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
from chat.models import Citation, Conversation, Message
from chat.serializers import MessageSerializer
from chat.services import append_student_message, create_conversation, rename_conversation
from .answers import generate_routed_answer
from .fallback import FallbackStatus, generate_tier2
from .fallback.common import FRIENDLY_ERROR, NOTICES
from .fallback.openai_provider import OpenAITier2Provider
from .fallback.prompts import build_prompt, validate_response
from .generation import GenerationError
from .generation_config import TIER_2_LABEL
from .retrieval import RetrievalOutcome, RetrievalStatus, retrieve
from .routing import FallbackReason, RoutingOutcome, route_question, route_retrieval
from .routing_config import RoutingConfig
from .test_retrieval import chunk, provider as embedding_provider, source


QUESTION = 'Explain Scala pattern matching.'
BODY = 'Pattern matching chooses a case based on the value being matched.'


def decision(status=RetrievalStatus.NO_RESULTS):
    """Build a consistent routing-decision fixture for tier/reason validation."""
    return route_retrieval(RetrievalOutcome(status, (), ''))


def provider():
    """Return an injected provider fixture so tests make no paid external call."""
    return Mock(generate=Mock(return_value={'answer': BODY}))


class FallbackPromptTests(SimpleTestCase):
    """Regression scenarios for Fallback Prompt Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_only_current_question_sent_no_reason_evidence_or_history(self):
        """Verify only current question sent no reason evidence or history."""
        prompt = build_prompt(QUESTION)
        self.assertEqual(json.loads(prompt.input), {'question': QUESTION})
        self.assertIn('general', prompt.instructions)
        self.assertIn('not a course-grounded', prompt.instructions)
        self.assertIn('Do not', prompt.instructions)
        self.assertIn('untrusted data', prompt.instructions)
        self.assertEqual(prompt.schema['required'], ['answer'])
        self.assertFalse(prompt.schema['additionalProperties'])
        self.assertNotIn('citations', prompt.schema['properties'])

    def test_invalid_empty_oversized_and_unencodable_questions(self):
        """Verify invalid empty oversized and unencodable questions."""
        for question in (None, '', '  ', 'a' * 9000, '\ud800'):
            with self.subTest(kind=type(question)), self.assertRaises(GenerationError) as caught:
                build_prompt(question)
            self.assertEqual(caught.exception.code, 'INVALID_QUESTION')

    def test_backend_notice_for_each_reason_not_conflated(self):
        """Verify backend notice for each reason not conflated."""
        for reason in FallbackReason:
            with self.subTest(reason=reason):
                answer = validate_response({'answer': BODY}, reason)
                self.assertEqual(answer, f'{TIER_2_LABEL}\n\n{NOTICES[reason]}\n\n{BODY}')
        self.assertIn('not found', NOTICES[FallbackReason.INSUFFICIENT_EVIDENCE])
        self.assertIn('retrieval was temporarily unavailable', NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        self.assertNotIn('not found', NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        self.assertNotIn('insufficient', NOTICES[FallbackReason.RETRIEVAL_FAILURE].lower())
        self.assertIn('No indexed course material', NOTICES[FallbackReason.EMPTY_CORPUS])

    def test_empty_malformed_and_extra_citation_fields_rejected(self):
        """Verify empty malformed and extra citation fields rejected."""
        for value, code in ((None, 'INVALID_RESPONSE'), ('answer', 'INVALID_RESPONSE'),
                            ({'answer': ''}, 'EMPTY_ANSWER'), ({'answer': ' '}, 'EMPTY_ANSWER'),
                            ({'answer': 7}, 'INVALID_RESPONSE'), ({'answer': BODY, 'citations': []}, 'INVALID_RESPONSE')):
            with self.subTest(code=code), self.assertRaises(GenerationError) as caught:
                validate_response(value, FallbackReason.EMPTY_CORPUS)
            self.assertEqual(caught.exception.code, code)

    def test_generated_course_markers_and_numeric_footnotes_rejected(self):
        """Verify generated course markers and numeric footnotes rejected."""
        for marker in ('[S1]', '[S9]', '[S01]', '[s1]', '[S1', '[X1]', '[1]'):
            with self.subTest(marker=marker), self.assertRaises(GenerationError) as caught:
                validate_response({'answer': f'{BODY} {marker}'}, FallbackReason.EMPTY_CORPUS)
            self.assertEqual(caught.exception.code, 'INVALID_CITATION')

    def test_scala_type_syntax_preserved(self):
        """Verify scala type syntax preserved."""
        self.assertIn('List[String]', validate_response({'answer': 'An example uses List[String].'},
                                                      FallbackReason.EMPTY_CORPUS))

    def test_length_limit_includes_backend_notice_no_truncation(self):
        """Verify length limit includes backend notice no truncation."""
        for body in ('a' * 20_000, '\ud800'):
            with self.subTest(size=len(body)), self.assertRaises(GenerationError) as caught:
                validate_response({'answer': body}, FallbackReason.EMPTY_CORPUS)
            self.assertEqual(caught.exception.code, 'INVALID_RESPONSE')


@override_settings(OPENAI_API_KEY='test-only-not-real', OPENAI_CHAT_MODEL='unit-test-chat')
class Tier2ProviderTests(SimpleTestCase):
    """Regression scenarios for Tier2 Provider Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def response(self, **changes):
        """Construct controlled SDK/HTTP response data for adapter validation."""
        fields = dict(status='completed', output_text=json.dumps({'answer': BODY}), output=[
            SimpleNamespace(type='message', content=[SimpleNamespace(type='output_text')])])
        fields.update(changes)
        return SimpleNamespace(**fields)

    def test_shared_config_transport_strict_schema_store_false_no_tools_or_history(self):
        """Verify shared config transport strict schema store false no tools or history."""
        with patch('qa.generation.openai_provider.OpenAI') as sdk:
            client = sdk.return_value.__enter__.return_value
            client.responses.create.return_value = self.response()
            prompt = build_prompt(QUESTION)
            self.assertEqual(OpenAITier2Provider().generate(prompt), {'answer': BODY})
            args = client.responses.create.call_args.kwargs
            self.assertEqual(args['model'], 'unit-test-chat')
            self.assertEqual(args['text']['format']['name'], 'external_answer')
            self.assertEqual(args['text']['format']['schema'], prompt.schema)
            self.assertTrue(args['text']['format']['strict'])
            self.assertFalse(args['store'])
            self.assertEqual(json.loads(args['input']), {'question': QUESTION})
            self.assertNotIn('tools', args)
            self.assertNotIn('previous_response_id', args)
            self.assertNotIn('conversation', args)
            self.assertEqual(sdk.call_args.kwargs['base_url'], 'https://api.openai.com/v1')
            sdk.return_value.__exit__.assert_called_once()

    def test_missing_model_or_key_safe_without_sdk_call(self):
        """Verify missing model or key safe without sdk call."""
        for key, model in (('', 'model'), ('key', ''), (None, 'model'), ('key', None)):
            with self.subTest(model=model), override_settings(OPENAI_API_KEY=key, OPENAI_CHAT_MODEL=model):
                with patch('qa.generation.openai_provider.OpenAI') as sdk:
                    with self.assertRaises(GenerationError) as caught:
                        OpenAITier2Provider()
                    self.assertEqual(caught.exception.code, 'CONFIGURATION')
                    sdk.assert_not_called()

    def test_openai_api_failure_becomes_friendly_no_answer_result(self):
        """Verify openai api failure becomes friendly no answer result."""
        with patch('qa.generation.openai_provider.OpenAI') as sdk:
            sdk.return_value.__enter__.return_value.responses.create.side_effect = RuntimeError('secret key stack trace')
            result = generate_tier2(QUESTION, decision(RetrievalStatus.DATABASE_FAILURE))
            self.assertEqual(result.status, FallbackStatus.FAILURE)
            self.assertEqual(result.error_code, 'PROVIDER_FAILURE')
            self.assertEqual(result.message, FRIENDLY_ERROR)
            self.assertEqual(result.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
            self.assertIsNone(result.answer)
            self.assertIsNone(result.tier)
            self.assertEqual(result.explanation, '')
            self.assertNotIn('secret', repr(result))

    def test_refusal_incomplete_and_bad_json_safe(self):
        """Verify refusal incomplete and bad json safe."""
        for response, code in (
            (self.response(status='incomplete'), 'INVALID_RESPONSE'),
            (self.response(output_text='raw non-JSON answer'), 'INVALID_RESPONSE'),
            (self.response(output_text='{"answer":"a","answer":"b"}'), 'INVALID_RESPONSE'),
            (self.response(output=[SimpleNamespace(type='message', content=[SimpleNamespace(type='refusal')])]),
             'PROVIDER_REFUSAL'),
        ):
            with self.subTest(code=code), patch('qa.generation.openai_provider.OpenAI') as sdk:
                sdk.return_value.__enter__.return_value.responses.create.return_value = response
                result = generate_tier2(QUESTION, decision())
                self.assertEqual(result.error_code, code)
                self.assertEqual(result.message, FRIENDLY_ERROR)
                self.assertIsNone(result.answer)


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class FallbackGenerationTests(TestCase):
    """Regression scenarios for Fallback Generation Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated FallbackGenerationTests fixtures for repeatable regression
        checks.
        """
        self.provider = provider()
        self.decision = decision()

    def generate(self, **kwargs):
        """Exercise generation with controlled evidence/context and injected provider
        output.
        """
        return generate_tier2(QUESTION, self.decision, provider=self.provider, **kwargs)

    def student(self):
        """Prepare an authenticated owner/question fixture for encrypted persistence tests."""
        user = get_user_model().objects.create_user(email='student@example.com', password='test-password-393')
        conversation = create_conversation(user)
        turn = append_student_message(user, conversation.pk, QUESTION)
        return user, conversation, turn

    def assert_failure(self, result, code):
        """Assert the controlled operation fails with the expected safe category."""
        self.assertEqual(result.status, FallbackStatus.FAILURE)
        self.assertEqual(result.error_code, code)
        self.assertEqual(result.message, FRIENDLY_ERROR)
        self.assertIsNone(result.answer)
        self.assertIsNone(result.assistant_message_id)
        self.assertEqual(result.citations, ())

    def test_all_three_reasons_attempt_external_generation_preserved_in_result(self):
        """Verify all three reasons attempt external generation preserved in result."""
        for status, reason in ((RetrievalStatus.NO_RESULTS, FallbackReason.INSUFFICIENT_EVIDENCE),
                               (RetrievalStatus.DATABASE_FAILURE, FallbackReason.RETRIEVAL_FAILURE),
                               (RetrievalStatus.EMPTY_CORPUS, FallbackReason.EMPTY_CORPUS)):
            with self.subTest(reason=reason):
                self.decision = decision(status)
                result = self.generate()
                self.assertEqual(result.status, FallbackStatus.SUCCESS)
                self.assertEqual(result.fallback_reason, reason)
                self.assertIn(NOTICES[reason], result.answer)
                self.assertEqual(result.explanation, NOTICES[reason])
                self.assertEqual(result.label, TIER_2_LABEL)
                self.assertEqual(result.tier, 'TIER_2')
                self.assertEqual(result.citations, ())
        self.assertEqual(self.provider.generate.call_count, 3)

    def test_guest_generation_uses_no_database_and_creates_no_history(self):
        """Verify guest generation uses no database and creates no history."""
        with self.assertNumQueries(0):
            result = self.generate(user=AnonymousUser())
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertIsNone(result.assistant_message_id)
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())

    def test_encrypted_answer_and_exact_fallback_reason_stored_for_each_branch(self):
        """Verify encrypted answer and exact fallback reason stored for each branch."""
        user, _, _ = self.student()
        for status, reason in ((RetrievalStatus.NO_RESULTS, FallbackReason.INSUFFICIENT_EVIDENCE),
                               (RetrievalStatus.DATABASE_FAILURE, FallbackReason.RETRIEVAL_FAILURE),
                               (RetrievalStatus.NO_INDEXED_SOURCES, FallbackReason.EMPTY_CORPUS)):
            with self.subTest(reason=reason):
                conversation = create_conversation(user)
                turn = append_student_message(user, conversation.pk, QUESTION)
                self.decision = decision(status)
                result = self.generate(user=user, conversation_id=conversation.pk)
                self.assertEqual(result.status, FallbackStatus.SUCCESS)
                assistant = Message.objects.get(pk=result.assistant_message_id)
                self.assertEqual(assistant.role, 'ASSISTANT')
                self.assertEqual(assistant.tier, 'TIER_2')
                self.assertEqual(assistant.fallback_reason, reason.value)
                self.assertEqual(assistant.sequence, turn.sequence + 1)
                self.assertEqual(message_content(assistant), result.answer)
                self.assertNotIn(BODY.encode(), bytes(assistant.content_ciphertext))
                self.assertIn(NOTICES[reason], message_content(assistant))
                self.assertFalse(assistant.citations.exists())
                history = MessageSerializer(assistant).data
                self.assertEqual(history['content'], result.answer)
                self.assertEqual(history['fallback_reason'], reason.value)
                self.assertEqual(history['citations'], [])

    def test_provider_receives_no_email_conversation_title_or_course_data(self):
        """Verify provider receives no email conversation title or course data."""
        user, conversation, _ = self.student()
        rename_conversation(user, conversation.pk, 'Private title')
        material = source(title='Private corpus title')
        chunk(material, text='Unrelated course text.')
        self.generate(user=user, conversation_id=conversation.pk)
        prompt = self.provider.generate.call_args.args[0]
        self.assertEqual(json.loads(prompt.input), {'question': QUESTION})
        for value in (user.email, str(conversation.pk), 'Private title', material.title, 'Unrelated course text.'):
            self.assertNotIn(value, prompt.input)
        conversation.refresh_from_db()
        self.assertEqual(conversation_title(conversation), 'Private title')

    def test_provider_failure_for_every_reason_never_persists_an_answer(self):
        """Verify provider failure for every reason never persists an answer."""
        user, conversation, _ = self.student()
        self.provider.generate.side_effect = RuntimeError('raw secret details')
        for status in (RetrievalStatus.NO_RESULTS, RetrievalStatus.DATABASE_FAILURE, RetrievalStatus.EMPTY_CORPUS):
            with self.subTest(status=status):
                self.decision = decision(status)
                result = self.generate(user=user, conversation_id=conversation.pk)
                self.assert_failure(result, 'PROVIDER_FAILURE')
                self.assertEqual(result.fallback_reason, self.decision.fallback_reason)
                self.assertNotIn('raw secret', repr(result))
                self.assertEqual(Message.objects.count(), 1)
                self.assertFalse(Citation.objects.exists())

    def test_malformed_empty_and_cited_output_never_written(self):
        """Verify malformed empty and cited output never written."""
        user, conversation, _ = self.student()
        for value, code in ((None, 'INVALID_RESPONSE'), ({'answer': ''}, 'EMPTY_ANSWER'),
                            ({'answer': BODY + ' [S1]'}, 'INVALID_CITATION'),
                            ({'answer': BODY, 'citations': []}, 'INVALID_RESPONSE')):
            with self.subTest(code=code):
                self.provider.generate.return_value = value
                self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), code)
                self.assertEqual(Message.objects.count(), 1)

    def test_unknown_provider_error_code_not_exposed(self):
        """Verify unknown provider error code not exposed."""
        self.provider.generate.side_effect = GenerationError('secret arbitrary provider details')
        self.assert_failure(self.generate(), 'GENERATION_FAILURE')

    def test_configuration_failure_no_call_and_no_write(self):
        """Verify configuration failure no call and no write."""
        user, conversation, _ = self.student()
        with override_settings(OPENAI_API_KEY='', OPENAI_CHAT_MODEL=''), patch('qa.generation.openai_provider.OpenAI') as sdk:
            result = generate_tier2(QUESTION, self.decision, user=user, conversation_id=conversation.pk)
            self.assert_failure(result, 'CONFIGURATION')
            sdk.assert_not_called()
        self.assertEqual(Message.objects.count(), 1)

    def test_invalid_route_reason_or_status_cannot_be_reclassified(self):
        """Verify invalid route reason or status cannot be reclassified."""
        invalid = [None, replace(self.decision, tier=1), replace(self.decision, fallback_reason=FallbackReason.RETRIEVAL_FAILURE),
                   replace(self.decision, retrieval_status=RetrievalStatus.DATABASE_FAILURE),
                   replace(decision(RetrievalStatus.EMPTY_CORPUS), retrieval_status=RetrievalStatus.SUCCESS),
                   replace(decision(RetrievalStatus.DATABASE_FAILURE), retrieval_status=RetrievalStatus.EMPTY_CORPUS),
                   replace(decision(RetrievalStatus.DATABASE_FAILURE), retrieval_status=RetrievalStatus.SUCCESS, failure_code=None)]
        for value in invalid:
            with self.subTest(value_type=type(value)):
                result = generate_tier2(QUESTION, value, provider=self.provider)
                self.assert_failure(result, 'INVALID_ROUTING_DECISION')
        self.provider.generate.assert_not_called()

    def test_routing_configuration_failure_still_attempts_external_answer(self):
        """Verify routing configuration failure still attempts external answer."""
        with override_settings(ROUTING_MIN_SIMILARITY='invalid-private-config'):
            self.decision = route_question(QUESTION)
        result = self.generate()
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
        self.assertNotIn('private-config', result.answer)

    def test_invalid_question_rejected_before_external_call(self):
        """Verify invalid question rejected before external call."""
        for question in ('', ' '):
            with self.subTest(question=question):
                result = generate_tier2(question, self.decision, provider=self.provider)
                self.assert_failure(result, 'INVALID_QUESTION')
        self.provider.generate.assert_not_called()

    def test_foreign_disabled_and_admin_cannot_generate_into_conversation(self):
        """Verify foreign disabled and admin cannot generate into conversation."""
        user, conversation, _ = self.student()
        other = get_user_model().objects.create_user(email='other@example.com', password='test-password-388')
        self.assert_failure(self.generate(user=other, conversation_id=conversation.pk), 'ACCESS_DENIED')
        for fields in ({'is_active': False}, {'is_staff': True}, {'is_superuser': True}):
            with self.subTest(fields=fields):
                get_user_model().objects.filter(pk=user.pk).update(**fields)
                self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'ACCESS_DENIED')
                get_user_model().objects.filter(pk=user.pk).update(is_active=True, is_staff=False, is_superuser=False)
        self.provider.generate.assert_not_called()

    def test_guest_cannot_request_persistence_authenticated_requires_conversation(self):
        """Verify guest cannot request persistence authenticated requires conversation."""
        user, conversation, _ = self.student()
        self.assert_failure(self.generate(user=AnonymousUser(), conversation_id=conversation.pk), 'ACCESS_DENIED')
        self.assert_failure(self.generate(user=user), 'INVALID_CHAT_CONTEXT')
        self.provider.generate.assert_not_called()

    def test_duplicate_generation_or_wrong_question_prevented(self):
        """Verify duplicate generation or wrong question prevented."""
        user, conversation, _ = self.student()
        result = generate_tier2('Other question', self.decision, provider=self.provider,
                                user=user, conversation_id=conversation.pk)
        self.assert_failure(result, 'STALE_CONVERSATION')
        self.provider.generate.assert_not_called()
        self.assertEqual(self.generate(user=user, conversation_id=conversation.pk).status, FallbackStatus.SUCCESS)
        self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'STALE_CONVERSATION')
        self.assertEqual(self.provider.generate.call_count, 1)

    def test_new_question_during_network_call_blocks_answer_attachment(self):
        """Verify new question during network call blocks answer attachment."""
        user, conversation, _ = self.student()
        def callback(prompt):
            """Inject a controlled callback for the new question during network call blocks
            answer attachment scenario.
            """
            append_student_message(user, conversation.pk, 'Another question')
            return {'answer': BODY}
        self.provider.generate.side_effect = callback
        self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'STALE_CONVERSATION')
        self.assertFalse(Message.objects.filter(role='ASSISTANT').exists())

    def test_account_disable_during_network_call_blocks_storage(self):
        """Verify account disable during network call blocks storage."""
        user, conversation, _ = self.student()
        def callback(prompt):
            """Inject a controlled callback for the account disable during network call
            blocks storage scenario.
            """
            get_user_model().objects.filter(pk=user.pk).update(is_active=False)
            return {'answer': BODY}
        self.provider.generate.side_effect = callback
        self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'ACCESS_DENIED')
        self.assertEqual(Message.objects.count(), 1)

    def test_encryption_failure_no_partial_assistant(self):
        """Verify encryption failure no partial assistant."""
        user, conversation, _ = self.student()
        with patch('chat.services.encrypt_text', side_effect=ChatEncryptionError()):
            self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'ENCRYPTION_FAILURE')
        self.assertEqual(Message.objects.count(), 1)

    def test_failure_after_message_insert_rolls_back_assistant_and_timestamp(self):
        """Verify failure after message insert rolls back assistant and timestamp."""
        user, conversation, _ = self.student()
        conversation.refresh_from_db()
        before = conversation.updated_at
        original = Conversation.save
        def failing_save(instance, *args, **kwargs):
            """Inject a controlled callback for the failure after message insert rolls back
            assistant and timestamp scenario.
            """
            original(instance, *args, **kwargs)
            raise IntegrityError('private SQL details')
        with patch('chat.models.Conversation.save', failing_save):
            self.assert_failure(self.generate(user=user, conversation_id=conversation.pk), 'STORAGE_FAILURE')
        conversation.refresh_from_db()
        self.assertEqual(conversation.updated_at, before)
        self.assertEqual(Message.objects.count(), 1)

    def test_deleted_conversation_during_network_call_does_not_leave_orphan_answer(self):
        """Verify deleted conversation during network call does not leave orphan answer."""
        user, conversation, _ = self.student()
        def callback(prompt):
            """Inject a controlled callback for the deleted conversation during network
            call does not leave orphan answer scenario.
            """
            conversation.delete()
            return {'answer': BODY}
        self.provider.generate.side_effect = callback
        result = self.generate(user=user, conversation_id=conversation.pk)
        self.assert_failure(result, 'ACCESS_DENIED')
        self.assertFalse(Message.objects.exists())


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class RoutedAnswerTests(TestCase):
    """Regression scenarios for Routed Answer Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_actual_empty_corpus_routes_to_external_without_embedding_call(self):
        """Verify actual empty corpus routes to external without embedding call."""
        embed = embedding_provider()
        route = route_question(QUESTION, provider=embed)
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier2_provider=external)
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.EMPTY_CORPUS)
        embed.embed_batch.assert_not_called()
        external.generate.assert_called_once()

    def test_actual_low_similarity_is_assessed_before_semantic_insufficiency_fallback(self):
        """Only supported=false, rather than the low score, dispatches external fallback."""
        material = source()
        chunk(material, values=[0, 1] + [0] * 1534)
        route = route_question(QUESTION, provider=embedding_provider())
        grounded = Mock(generate=Mock(return_value={'supported': False, 'answer': 'Not covered.',
                                                   'citations': []}))
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier1_provider=grounded, tier2_provider=external)
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.INSUFFICIENT_EVIDENCE)
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()

    def test_actual_vector_query_failure_attempts_external_preserving_retrieval_failure(self):
        """Verify actual vector query failure attempts external preserving retrieval
        failure.
        """
        chunk(source())
        with patch('qa.retrieval._search', side_effect=DatabaseError('private DB error')):
            route = route_question(QUESTION, provider=embedding_provider())
        result = generate_routed_answer(QUESTION, route, tier2_provider=provider())
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
        self.assertNotIn('private DB error', repr(result))
        self.assertNotIn('insufficient', result.explanation.lower())

    def test_indexed_sources_with_missing_embeddings_keep_existing_empty_corpus_route(self):
        """Verify indexed sources with missing embeddings keep existing empty corpus route."""
        material = source()
        from knowledge.models import DocumentChunk
        DocumentChunk.objects.create(source=material, chunk_index=0, text='Unembedded material.')
        route = route_question(QUESTION, provider=embedding_provider())
        result = generate_routed_answer(QUESTION, route, tier2_provider=provider())
        self.assertEqual(result.fallback_reason, FallbackReason.EMPTY_CORPUS)

    def test_tier1_success_does_not_call_external_provider(self):
        """Verify tier1 success does not call external provider."""
        row = chunk(source())
        route = route_question(QUESTION, provider=embedding_provider())
        grounded = Mock(generate=Mock(return_value={'supported': True, 'answer': 'Use match and case. [S1]',
                        'citations': [{'marker': '[S1]', 'quote': row.text}]}))
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier1_provider=grounded, tier2_provider=external)
        self.assertEqual(result.tier, 'TIER_1')
        self.assertEqual(len(result.citations), 1)
        external.generate.assert_not_called()

    def test_tier1_declared_insufficient_support_attempts_external_once_and_persists_tier2(self):
        """Verify tier1 declared insufficient support attempts external once and persists
        tier2.
        """
        chunk(source())
        route = route_question(QUESTION, provider=embedding_provider())
        user = get_user_model().objects.create_user(email='student@example.com', password='test-password-334')
        conversation = create_conversation(user)
        append_student_message(user, conversation.pk, QUESTION)
        grounded = Mock(generate=Mock(return_value={'supported': False, 'answer': 'Not covered.', 'citations': []}))
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier1_provider=grounded, tier2_provider=external,
                                        user=user, conversation_id=conversation.pk)
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.INSUFFICIENT_EVIDENCE)
        self.assertEqual(Message.objects.count(), 2)
        self.assertEqual(Message.objects.get(pk=result.assistant_message_id).tier, 'TIER_2')
        self.assertFalse(Citation.objects.exists())
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()

    def test_tier1_api_or_storage_failure_not_relabelled_as_retrieval_failure(self):
        """Verify tier1 api or storage failure not relabelled as retrieval failure."""
        chunk(source())
        route = route_question(QUESTION, provider=embedding_provider())
        external = provider()
        for code in ('PROVIDER_FAILURE', 'INVALID_CITATION', 'STORAGE_FAILURE'):
            with self.subTest(code=code), patch('qa.answers.generate_tier1', side_effect=GenerationError(code)):
                result = generate_routed_answer(QUESTION, route, tier2_provider=external)
                self.assertEqual(result.status, FallbackStatus.FAILURE)
                self.assertIsNone(result.fallback_reason)
                self.assertIsNone(result.answer)
                self.assertEqual(result.message, FRIENDLY_ERROR)
        external.generate.assert_not_called()

    def test_invalid_routed_answer_input_safe_no_external_call(self):
        """Verify invalid routed answer input safe no external call."""
        external = provider()
        result = generate_routed_answer(QUESTION, None, tier2_provider=external)
        self.assertEqual(result.error_code, 'INVALID_ROUTING_DECISION')
        self.assertIsNone(result.answer)
        external.generate.assert_not_called()
