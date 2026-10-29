"""Thesis case E06: actual assertions moved from test.backend.qa.test_technical_recovery."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
    def test_provider_failure_or_refusal_during_quotation_repair_does_not_recover(self):
        for code in ('PROVIDER_FAILURE', 'PROVIDER_REFUSAL'):
            with self.subTest(code=code):
                self.grounded.generate.side_effect = [payload(quote='Not contiguous'), GenerationError(code)]
                self.assertEqual(self.ask().result.error_code, code)
        self.external.generate.assert_not_called()

    def test_tier2_persistence_failure_cannot_report_success(self):
        chat = create_conversation(self.user)
        self.grounded.generate.return_value = payload('Invalid [S99]')
        with patch('qa.fallback.service.append_assistant_message', side_effect=DatabaseError('Synthetic failure')):
            result = self.ask(user=self.user, conversation_id=chat.pk).result
        self.assertEqual(result.error_code, 'STORAGE_FAILURE')
        self.assertEqual(result.fallback_reason, FallbackReason.CITATION_VALIDATION_FAILURE)
        self.assertEqual(chat.messages.count(), 1)
