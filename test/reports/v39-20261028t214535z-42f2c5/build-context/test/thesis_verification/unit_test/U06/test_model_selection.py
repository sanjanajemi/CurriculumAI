"""Thesis case U06: actual assertions moved from test.backend.qa.test_model_selection."""
from test.thesis_verification.shared.qa.test_model_selection import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_model_selection import GenerationModelSelectionTests as _GenerationModelSelectionTestsFixture


class GenerationModelSelectionTests(_GenerationModelSelectionTestsFixture):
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
