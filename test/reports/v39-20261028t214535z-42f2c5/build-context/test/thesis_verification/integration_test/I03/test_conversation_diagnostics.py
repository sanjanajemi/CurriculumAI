"""Thesis case I03: actual assertions moved from test.backend.qa.test_conversation_diagnostics."""
from test.thesis_verification.shared.qa.test_conversation_diagnostics import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_conversation_diagnostics import ConversationDiagnosticTests as _ConversationDiagnosticTestsFixture


class ConversationDiagnosticTests(_ConversationDiagnosticTestsFixture):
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
