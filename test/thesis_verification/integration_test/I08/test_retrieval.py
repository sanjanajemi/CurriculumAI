"""Thesis case I08: actual assertions moved from test.backend.qa.test_retrieval."""
from test.thesis_verification.shared.qa.test_retrieval import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_retrieval import RetrievalTests as _RetrievalTestsFixture


class RetrievalTests(_RetrievalTestsFixture):
    #Final — Chapter 5 §5.4: real pgvector cosine ordering
    def test_relevant_chunk_ranks_above_irrelevant_chunk_with_real_cosine_scores(self):
        owner = source()
        irrelevant = chunk(owner, index=0, values=vector(0, 1), text='Baking bread requires flour.')
        relevant = chunk(owner, index=1)
        partial = chunk(owner, index=2, values=vector(0.8, 0.6), text='Scala case expressions.')
        outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.SUCCESS)
        self.assertEqual([row.chunk_id for row in outcome.results], [relevant.pk, partial.pk, irrelevant.pk])
        for row, expected in zip(outcome.results, (0, 0.2, 1)):
            self.assertAlmostEqual(row.distance, expected, places=6)
            self.assertAlmostEqual(row.similarity, 1 - expected, places=6)
