"""Thesis case E04: actual assertions moved from test.backend.qa.test_hybrid_routing."""
from test.thesis_verification.shared.qa.test_hybrid_routing import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_hybrid_routing import HybridRoutingTests as _HybridRoutingTestsFixture


class HybridRoutingTests(_HybridRoutingTestsFixture):
    def test_empty_corpus_remains_distinct_and_skips_embedding(self):
        """No source material needs neither a query embedding nor a grounded assessment."""
        KnowledgeSource.objects.all().delete()
        response, _, embed, grounded, external = self.ask('Explain filtering.', self.supported())
        self.assertEqual(response.result.fallback_reason, FallbackReason.EMPTY_CORPUS)
        self.assertEqual(response.result.explanation, NOTICES[FallbackReason.EMPTY_CORPUS])
        embed.embed_batch.assert_not_called()
        grounded.generate.assert_not_called()
        external.generate.assert_called_once()
