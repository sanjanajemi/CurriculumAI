"""Thesis case U05: actual assertions moved from test.backend.qa.test_technical_recovery."""
from test.thesis_verification.shared.qa.test_technical_recovery import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_technical_recovery import TechnicalRecoveryTests as _TechnicalRecoveryTestsFixture


class TechnicalRecoveryTests(_TechnicalRecoveryTestsFixture):
    #Final — Chapter 5 §5.5: protected failures cannot trigger inappropriate fallback
    def test_security_provider_and_integrity_failures_never_trigger_recovery(self):
        decision = route_question(QUESTION, provider=self.embed)
        for code in ('ACCESS_DENIED', 'STALE_CONVERSATION', 'PROVIDER_REFUSAL', 'PROVIDER_FAILURE',
                     'DATABASE_FAILURE', 'STORAGE_FAILURE', 'ENCRYPTION_FAILURE',
                     'INVALID_CONTEXT', 'CONFIGURATION', 'INVALID_EVIDENCE'):
            with self.subTest(code=code), patch('qa.answers.generate_tier1', side_effect=GenerationError(code)):
                result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
                self.assertEqual(result.status, FallbackStatus.FAILURE)
                self.assertIsNone(result.fallback_reason)
        self.external.generate.assert_not_called()

    def test_retrieval_failure_has_its_own_diagnostic_category(self):
        decision = replace(route_question(QUESTION, provider=self.embed), tier=2,
                           outcome=RoutingOutcome.TIER_2_RETRIEVAL_FAILURE,
                           fallback_reason=FallbackReason.RETRIEVAL_FAILURE,
                           retrieval_status=RetrievalStatus.DATABASE_FAILURE, evidence=())
        with answer_diagnostics() as trace, self.assertLogs('qa.diagnostics', level='INFO') as logs:
            result = generate_routed_answer(QUESTION, decision, tier2_provider=self.external)
            trace.report(result)
        record = json.loads(logs.records[0].getMessage())
        self.assertEqual(record['fallback_category'], 'RETRIEVAL_FAILURE')
        self.assertEqual(record['outcome'], 'RETRIEVAL_FALLBACK_SUCCESS')
        self.assertFalse(record['technical_fallback_initiated'])
