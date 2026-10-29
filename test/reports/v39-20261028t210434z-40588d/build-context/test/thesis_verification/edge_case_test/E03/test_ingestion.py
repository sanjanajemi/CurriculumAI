"""Thesis case E03: actual assertions moved from test.backend.knowledge.test_ingestion."""
from test.thesis_verification.shared.knowledge.test_ingestion import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_ingestion import IngestionPipelineTests as _IngestionPipelineTestsFixture


class IngestionPipelineTests(_IngestionPipelineTestsFixture):
    #Final — Chapter 5 §5.3: unusable vectors fail safely without stopping the queue
    def test_zero_vector_fails_and_next_source_still_indexes(self):
        """Legal pgvector zero values must fail ingestion rather than publish unusable evidence."""
        bad, good = self.source(), self.source()
        fake = provider()
        fake.embed_batch.side_effect = [[[0.0] * 1536] * 2, [[0.25] * 1536] * 2]
        result = IngestionWorker(provider=fake).run()
        bad.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual((result.failed, result.indexed), (1, 1))
        self.assertEqual((bad.status, bad.failed_stage), ('FAILED', 'VECTOR_INDEXING'))
        self.assertEqual(bad.error_message, 'Stored vectors did not pass verification.')
        self.assertEqual(good.status, 'INDEXED')

    def test_retry_restarts_extraction_and_replaces_partial_chunks(self):
        source = self.source()
        fake = provider()
        fake.embed_batch.side_effect = EmbeddingError('PROVIDER_FAILED')
        IngestionWorker(provider=fake).run()
        old_ids = list(source.chunks.values_list('id', flat=True))
        admin = get_user_model().objects.create_user('retry-admin@example.org', is_staff=True)
        services.retry_source(admin, source.pk)
        with patch('knowledge.ingestion.extract_source', wraps=ingestion.extract_source) as extract:
            result = IngestionWorker(provider=provider()).run()
        self.assertEqual(result.indexed, 1)
        extract.assert_called_once()
        self.assertTrue(set(old_ids).isdisjoint(source.chunks.values_list('id', flat=True)))
        self.assertEqual(source.chunks.count(), 2)
