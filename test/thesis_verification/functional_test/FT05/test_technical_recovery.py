"""Thesis case FT05: actual assertions moved from test.backend.qa.test_technical_recovery."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
    def test_malformed_structure_empty_answer_and_invalid_citation_shape_recover(self):
        for value in (None, {'answer': 'Missing contract'}, {**payload(), 'supported': 'true'}, payload('')):
            with self.subTest(value=value):
                self.embed.reset_mock(); self.grounded.reset_mock(); self.external.reset_mock()
                self.grounded.generate.return_value = value
                self.assert_recovered(self.ask(), FallbackReason.RESPONSE_VALIDATION_FAILURE)
                self.grounded.generate.assert_called_once()
