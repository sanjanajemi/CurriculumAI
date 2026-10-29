"""Thesis case E04: actual assertions moved from test.backend.qa.test_api."""
from test.thesis_verification.shared.qa.test_api import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_api import AnswerAPITests as _AnswerAPITestsFixture


class AnswerAPITests(_AnswerAPITestsFixture):
    def test_insufficient_evidence_is_distinct_from_retrieval_failure(self):
        """Semantic refusal and technical retrieval failure keep distinct HTTP notices."""
        chunk(source(), values=vector(0, 1))
        self.grounded.generate.return_value = {'supported': False, 'answer': 'Not covered.',
                                              'citations': []}
        weak = self.ask().json()
        self.assertEqual(weak['fallback_reason'], 'INSUFFICIENT_EVIDENCE')
        self.assertEqual(weak['notice'], NOTICES[FallbackReason.INSUFFICIENT_EVIDENCE])
        with patch('qa.retrieval._search', side_effect=DatabaseError('private-sql')):
            failed = self.ask().json()
        self.assertEqual(failed['fallback_reason'], 'RETRIEVAL_FAILURE')
        self.assertEqual(failed['notice'], NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        self.assertNotIn('private-sql', json.dumps(failed))
