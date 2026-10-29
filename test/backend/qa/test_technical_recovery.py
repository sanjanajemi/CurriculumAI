"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryMigrationTests as _TechnicalRecoveryMigrationTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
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

    def test_broken_transaction_blocks_technical_recovery(self):
        decision = route_question(QUESTION, provider=self.embed)
        with patch('qa.answers.generate_tier1', side_effect=GenerationError('INVALID_CITATION')), \
                patch.object(connection, 'needs_rollback', True):
            result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
        self.assertEqual(result.error_code, 'DATABASE_FAILURE')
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


class TechnicalRecoveryMigrationTests(_TechnicalRecoveryMigrationTestsFixture):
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
