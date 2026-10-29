"""Thesis case U05: actual assertions moved from test.backend.qa.test_fallback."""
from test.thesis_verification.shared.qa.test_fallback import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_fallback import FallbackPromptTests as _FallbackPromptTestsFixture


class FallbackPromptTests(_FallbackPromptTestsFixture):
    def test_backend_notice_for_each_reason_not_conflated(self):
        for reason in FallbackReason:
            with self.subTest(reason=reason):
                answer = validate_response({'answer': BODY}, reason)
                self.assertEqual(answer, f'{TIER_2_LABEL}\n\n{NOTICES[reason]}\n\n{BODY}')
        self.assertIn('not found', NOTICES[FallbackReason.INSUFFICIENT_EVIDENCE])
        self.assertIn('retrieval was temporarily unavailable', NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        self.assertNotIn('not found', NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        self.assertNotIn('insufficient', NOTICES[FallbackReason.RETRIEVAL_FAILURE].lower())
        self.assertIn('No indexed course material', NOTICES[FallbackReason.EMPTY_CORPUS])
