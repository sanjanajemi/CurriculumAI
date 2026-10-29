"""Thesis case E08: actual assertions moved from test.backend.qa.test_technical_recovery."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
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
