"""Thesis case E05: actual assertions moved from test.backend.qa.test_technical_recovery."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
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
