"""Regression tests for the qa backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from dataclasses import asdict
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
import uuid

from django.db import DatabaseError, connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from knowledge.embedding_config import EMBEDDING_DIMENSIONS, EMBEDDING_MAX_INPUT_BYTES, EMBEDDING_MODEL_ID
from knowledge.embeddings import EmbeddingError
from knowledge.models import DocumentChunk, KnowledgeSource
from .retrieval import RetrievalStatus, retrieve
from .retrieval_config import DEFAULT_TOP_K, MAX_TOP_K, RetrievalConfig


def vector(x=1.0, y=0.0):
    """Build a deterministic vector fixture for dimension and semantic-ranking checks."""
    return [x, y] + [0.0] * (EMBEDDING_DIMENSIONS - 2)


def provider(values=None):
    """Return an injected embedding provider fixture; no real external request is made."""
    fake = Mock(model=EMBEDDING_MODEL_ID)
    fake.embed_batch.side_effect = lambda texts: [vector() if values is None else values for _ in texts]
    return fake


def source(*, status='INDEXED', source_type='WEBSITE', title='Scala course', source_id=None):
    """Create an isolated source fixture with controlled lifecycle state."""
    fields = {'title': title, 'source_type': source_type, 'status': status}
    if source_id is not None:
        fields['id'] = source_id
    if source_type == 'WEBSITE':
        fields['source_url'] = 'https://example.com/scala'
    else:
        extension = source_type.lower()
        fields.update(file=f'knowledge_sources/private/material.{extension}',
                      original_filename=f'material.{extension}')
    return KnowledgeSource.objects.create(**fields)


def chunk(owner, *, index=0, values=None, text='Scala pattern matching uses match and case.', **fields):
    """Create a source-linked text/vector fixture for ranking and metadata checks."""
    return DocumentChunk.objects.create(
        source=owner, chunk_index=index, text=text,
        embedding=vector() if values is None else values,
        embedding_model=EMBEDDING_MODEL_ID, **fields,
    )


class RetrievalConfigurationTests(SimpleTestCase):
    """Regression scenarios for Retrieval Configuration Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    @override_settings(RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
    def test_initial_defaults_are_central_and_cutoff_is_disabled(self):
        """Verify initial defaults are central and cutoff is disabled."""
        self.assertEqual(RetrievalConfig.from_settings(), RetrievalConfig())
        self.assertEqual(DEFAULT_TOP_K, 5)
        self.assertIsNone(RetrievalConfig().max_distance)

    @override_settings(RETRIEVAL_TOP_K='7', RETRIEVAL_MAX_DISTANCE='0.4')
    def test_environment_string_settings_are_parsed(self):
        """Verify environment string settings are parsed."""
        self.assertEqual(RetrievalConfig.from_settings(), RetrievalConfig(top_k=7, max_distance=0.4))

    def test_top_k_bounds_and_types_are_checked(self):
        """Verify top k bounds and types are checked."""
        for value in (0, -1, MAX_TOP_K + 1, True, 2.5, '5'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                RetrievalConfig(top_k=value)
        self.assertEqual(RetrievalConfig(top_k=MAX_TOP_K).top_k, MAX_TOP_K)

    def test_distance_bounds_and_nonfinite_types_are_checked(self):
        """Verify distance bounds and nonfinite types are checked."""
        for value in (-0.1, 2.1, float('nan'), float('inf'), True, '0.4'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                RetrievalConfig(max_distance=value)
        self.assertEqual(RetrievalConfig(max_distance=0).max_distance, 0)
        self.assertEqual(RetrievalConfig(max_distance=2).max_distance, 2)

    def test_bad_environment_configuration_uses_fixed_error(self):
        """Verify bad environment configuration uses fixed error."""
        for top_k, distance in (('private-value', ''), ('', ''), ('2.5', ''),
                                (True, ''), ('5', 'private-value'), ('5', 'nan'), ('5', 'inf')):
            with self.subTest(top_k=top_k, distance=distance), override_settings(
                RETRIEVAL_TOP_K=top_k, RETRIEVAL_MAX_DISTANCE=distance,
            ):
                with self.assertRaises(ValueError) as caught:
                    RetrievalConfig.from_settings()
                self.assertEqual(str(caught.exception), 'Invalid retrieval configuration.')


@override_settings(RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class RetrievalTests(TestCase):
    """Regression scenarios for Retrieval Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated RetrievalTests fixtures for repeatable regression checks."""
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI',
                               side_effect=AssertionError('Real OpenAI is forbidden in retrieval tests.'))
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.fake = provider()

    def search(self, **kwargs):
        """Run semantic retrieval over isolated vectors with a mocked embedding provider."""
        return retrieve('What is pattern matching in Scala?', provider=self.fake, **kwargs)

    def test_relevant_chunk_ranks_above_irrelevant_chunk_with_real_cosine_scores(self):
        """Verify relevant chunk ranks above irrelevant chunk with real cosine scores."""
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

    def test_searches_across_sources_and_source_types(self):
        """Verify searches across sources and source types."""
        for index, kind in enumerate(KnowledgeSource.SourceType.values):
            chunk(source(source_type=kind, title=f'Course {kind}'), values=vector(1, index * 0.1))
        self.assertEqual({row.source_type for row in self.search().results}, set(KnowledgeSource.SourceType.values))

    def test_configurable_top_k_limits_the_database_query(self):
        """Verify configurable top k limits the database query."""
        owner = source()
        for index in range(8):
            chunk(owner, index=index, values=vector(1, index * 0.1))
        with CaptureQueriesContext(connection) as captured:
            outcome = self.search(config=RetrievalConfig(top_k=3))
        self.assertEqual([row.chunk_index for row in outcome.results], [0, 1, 2])
        ranked_sql = [item['sql'] for item in captured.captured_queries if ' <=> ' in item['sql']]
        self.assertEqual(len(ranked_sql), 1)
        self.assertIn('LIMIT 3', ranked_sql[0])
        self.assertIn('INDEXED', ranked_sql[0])
        self.assertNotIn('knowledge_sources/private', ranked_sql[0])

    @override_settings(RETRIEVAL_TOP_K='2')
    def test_default_service_uses_central_settings(self):
        """Verify default service uses central settings."""
        owner = source()
        for index in range(3):
            chunk(owner, index=index)
        self.assertEqual(len(self.search().results), 2)

    def test_all_non_indexed_statuses_are_excluded_even_with_better_vectors(self):
        """Verify all non indexed statuses are excluded even with better vectors."""
        expected = chunk(source(), values=vector(0, 1))
        for status in KnowledgeSource.Status.values:
            if status != 'INDEXED':
                chunk(source(status=status))
        self.assertEqual([row.chunk_id for row in self.search(config=RetrievalConfig(top_k=1)).results],
                         [expected.pk])

    def test_source_becoming_pending_deletion_during_embedding_is_excluded(self):
        """Verify source becoming pending deletion during embedding is excluded."""
        removed = source()
        chunk(removed)
        expected = chunk(source(), values=vector(0, 1))
        def mark_pending(texts):
            """Move the fixture source into pending deletion during the simulated provider
            wait.
            """
            KnowledgeSource.objects.filter(pk=removed.pk).update(status='PENDING_DELETION')
            return [vector()]
        self.fake.embed_batch.side_effect = mark_pending
        self.assertEqual([row.chunk_id for row in self.search().results], [expected.pk])

    def test_all_sources_losing_eligibility_during_embedding_returns_no_results(self):
        """Verify all sources losing eligibility during embedding returns no results."""
        owner = source()
        chunk(owner)
        def mark_failed(texts):
            """Remove fixture source eligibility during the simulated provider wait."""
            KnowledgeSource.objects.filter(pk=owner.pk).update(status='FAILED')
            return [vector()]
        self.fake.embed_batch.side_effect = mark_failed
        self.assertEqual(self.search().status, RetrievalStatus.NO_RESULTS)

    def test_missing_embeddings_and_blank_text_are_excluded(self):
        """Verify missing embeddings and blank text are excluded."""
        owner = source()
        DocumentChunk.objects.create(source=owner, chunk_index=0, text='Unembedded text')
        chunk(owner, index=1, text=' \n\t')
        expected = chunk(owner, index=2, values=vector(0, 1))
        self.assertEqual([row.chunk_id for row in self.search().results], [expected.pk])

    def test_zero_stored_vector_is_excluded_from_cosine_search(self):
        """Verify zero stored vector is excluded from cosine search."""
        owner = source()
        chunk(owner, values=vector(0, 0))
        expected = chunk(owner, index=1, values=vector(0, 1))
        self.assertEqual([row.chunk_id for row in self.search().results], [expected.pk])

    def test_empty_corpus_skips_paid_embedding(self):
        """Verify empty corpus skips paid embedding."""
        outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.EMPTY_CORPUS)
        self.assertEqual(outcome.results, ())
        self.fake.embed_batch.assert_not_called()

    def test_no_indexed_sources_skips_paid_embedding(self):
        """Verify no indexed sources skips paid embedding."""
        chunk(source(status='QUEUED'))
        self.assertEqual(self.search().status, RetrievalStatus.NO_INDEXED_SOURCES)
        self.fake.embed_batch.assert_not_called()

    def test_indexed_source_without_chunks_is_controlled(self):
        """Verify indexed source without chunks is controlled."""
        source()
        self.assertEqual(self.search().status, RetrievalStatus.NO_SEARCHABLE_CHUNKS)
        self.fake.embed_batch.assert_not_called()

    def test_only_missing_or_zero_embeddings_are_not_searchable(self):
        """Verify only missing or zero embeddings are not searchable."""
        owner = source()
        DocumentChunk.objects.create(source=owner, chunk_index=0, text='Not embedded')
        chunk(owner, index=1, values=vector(0, 0))
        self.assertEqual(self.search().status, RetrievalStatus.NO_SEARCHABLE_CHUNKS)
        self.fake.embed_batch.assert_not_called()

    def test_preserves_page_slide_locator_title_and_full_phase9_metadata(self):
        """Verify preserves page slide locator title and full phase9 metadata."""
        owner = source(source_type='PPTX', title='Week 6: Pattern Matching')
        metadata = {
            'source': {'id': str(owner.pk), 'title': owner.title, 'type': 'PPTX',
                       'original_filename': 'material.pptx', 'url': ''},
            'extraction': {'slide_count': 12, 'document_title': 'Pattern Matching'},
            'locations': [{'page_number': None, 'slide_number': 4, 'locator': 'Slide 4',
                           'segment_index': 0, 'extraction': {'section_heading': 'Cases'}}],
            'chunking': {'strategy': 'characters-v1', 'size_chars': 1200, 'overlap_chars': 200},
        }
        expected = chunk(owner, page_number=2, slide_number=4, locator='Slide 4; Cases', metadata=metadata)
        row = self.search().results[0]
        self.assertEqual((row.chunk_id, row.source_id, row.source_title, row.source_type,
                          row.page_number, row.slide_number, row.locator, row.text),
                         (expected.pk, owner.pk, owner.title, 'PPTX', 2, 4, 'Slide 4; Cases', expected.text))
        self.assertEqual(row.metadata, metadata)
        row.metadata['locations'][0]['locator'] = 'Changed by caller'
        expected.refresh_from_db()
        self.assertEqual(expected.metadata, metadata)
        serialized = json.dumps(asdict(row), default=str)
        self.assertNotIn('knowledge_sources/private', serialized)
        self.assertNotIn('embedding', serialized)

    def test_website_url_and_section_metadata_are_preserved(self):
        """Verify website url and section metadata are preserved."""
        metadata = {'source': {'url': 'https://example.com/scala'},
                    'extraction': {'page_title': 'Scala'},
                    'locations': [{'extraction': {'section_heading': 'Patterns'}}]}
        chunk(source(), metadata=metadata, locator='Patterns')
        self.assertEqual(self.search().results[0].metadata, metadata)

    def test_equal_distances_have_deterministic_source_then_chunk_order(self):
        """Verify equal distances have deterministic source then chunk order."""
        earlier = source(source_id=uuid.UUID(int=1))
        later = source(source_id=uuid.UUID(int=2))
        chunk(later, index=0)
        chunk(earlier, index=1)
        chunk(earlier, index=0)
        expected = [(earlier.pk, 0), (earlier.pk, 1), (later.pk, 0)]
        for _ in range(2):
            self.assertEqual([(row.source_id, row.chunk_index) for row in self.search().results], expected)

    def test_optional_distance_filter_is_inclusive_and_disabled_by_default(self):
        """Verify optional distance filter is inclusive and disabled by default."""
        owner = source()
        chunk(owner)
        chunk(owner, index=1, values=vector(0, 1))
        chunk(owner, index=2, values=vector(-1, 0))
        self.assertEqual(len(self.search().results), 3)
        result = self.search(config=RetrievalConfig(max_distance=1))
        self.assertEqual([row.chunk_index for row in result.results], [0, 1])
        self.assertEqual(result.status, RetrievalStatus.SUCCESS)

    def test_no_results_with_explicit_cutoff_is_not_a_technical_failure(self):
        """Verify no results with explicit cutoff is not a technical failure."""
        chunk(source(), values=vector(0, 1))
        outcome = self.search(config=RetrievalConfig(max_distance=0.4))
        self.assertEqual(outcome.status, RetrievalStatus.NO_RESULTS)
        self.assertEqual(outcome.results, ())

    def test_weak_and_negative_scores_do_not_trigger_routing_or_generation(self):
        """Verify weak and negative scores do not trigger routing or generation."""
        chunk(source(), values=vector(-1, 0))
        outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.SUCCESS)
        self.assertEqual(outcome.results[0].similarity, -1)
        self.assertFalse(hasattr(outcome, 'tier'))
        self.assertFalse(hasattr(outcome, 'sufficient'))
        self.sdk.assert_not_called()

    def test_query_is_embedded_unchanged_and_never_persisted(self):
        """Verify query is embedded unchanged and never persisted."""
        expected = chunk(source())
        before = list(DocumentChunk.objects.values())
        question = '  How does match { case x => x } work?\n'
        with CaptureQueriesContext(connection) as captured:
            outcome = retrieve(question, provider=self.fake)
        self.fake.embed_batch.assert_called_once_with([question])
        self.assertEqual(outcome.status, RetrievalStatus.SUCCESS)
        self.assertEqual(list(DocumentChunk.objects.values()), before)
        self.assertEqual(DocumentChunk.objects.get(pk=expected.pk).embedding, vector())
        self.assertFalse(any(query['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             for query in captured.captured_queries))

    def test_invalid_questions_are_rejected_before_database_or_provider_calls(self):
        """Verify invalid questions are rejected before database or provider calls."""
        for question in ('', ' \n\t', None, 42, 'x' * (EMBEDDING_MAX_INPUT_BYTES + 1), '\ud800'):
            with self.subTest(question_type=type(question).__name__), CaptureQueriesContext(connection) as queries:
                outcome = retrieve(question, provider=self.fake)
            self.assertEqual(outcome.status, RetrievalStatus.INVALID_QUERY)
            self.assertEqual(len(queries), 0)
        self.fake.embed_batch.assert_not_called()

    def test_bad_retrieval_configuration_skips_database_and_provider(self):
        """Verify bad retrieval configuration skips database and provider."""
        with override_settings(RETRIEVAL_TOP_K='private-value'), CaptureQueriesContext(connection) as queries:
            outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.CONFIGURATION_ERROR)
        self.assertEqual(len(queries), 0)
        self.assertEqual(self.search(config=object()).status, RetrievalStatus.CONFIGURATION_ERROR)
        self.fake.embed_batch.assert_not_called()

    def test_provider_and_configuration_errors_have_safe_structured_outcomes(self):
        """Verify provider and configuration errors have safe structured outcomes."""
        chunk(source())
        for failure, status in ((EmbeddingError('CONFIGURATION'), RetrievalStatus.CONFIGURATION_ERROR),
                                (EmbeddingError('PROVIDER_FAILED'), RetrievalStatus.EMBEDDING_FAILURE),
                                (RuntimeError('private key and request'), RetrievalStatus.EMBEDDING_FAILURE)):
            self.fake.embed_batch.side_effect = failure
            outcome = self.search()
            self.assertEqual(outcome.status, status)
            self.assertEqual(outcome.results, ())
            self.assertNotIn('private', outcome.message)

    def test_unsupported_provider_model_is_rejected(self):
        """Verify unsupported provider model is rejected."""
        chunk(source())
        self.fake.model = 'text-embedding-3-large'
        self.assertEqual(self.search().status, RetrievalStatus.CONFIGURATION_ERROR)
        self.fake.embed_batch.assert_not_called()

    def test_malformed_and_zero_query_vectors_are_rejected_without_search(self):
        """Verify malformed and zero query vectors are rejected without search."""
        chunk(source())
        malformed = [vector()[:-1], vector() + [0], vector(0, 0)]
        malformed.extend([[value] + vector()[1:] for value in (float('nan'), float('inf'),
                         1e100, True, '1', None)])
        with patch('qa.retrieval._search') as search:
            for values in malformed:
                with self.subTest(first_type=type(values[0]).__name__):
                    self.fake.embed_batch.side_effect = lambda texts, values=values: [values]
                    self.assertEqual(self.search().status, RetrievalStatus.INVALID_QUERY_VECTOR)
            search.assert_not_called()

    def test_wrong_query_vector_count_is_rejected(self):
        """Verify wrong query vector count is rejected."""
        chunk(source())
        self.fake.embed_batch.side_effect = lambda texts: []
        self.assertEqual(self.search().status, RetrievalStatus.INVALID_QUERY_VECTOR)

    def test_fixed_storage_dimensions_and_nonfinite_values_are_enforced_by_postgresql(self):
        """Verify fixed storage dimensions and nonfinite values are enforced by postgresql."""
        expected = chunk(source())
        with connection.cursor() as cursor:
            cursor.execute('SELECT vector_dims(embedding) FROM knowledge_documentchunk WHERE id = %s', [expected.pk])
            self.assertEqual(cursor.fetchone()[0], 1536)
        for value in (vector()[:-1], [float('nan')] + vector()[1:], [float('inf')] + vector()[1:]):
            with self.subTest(first=value[0]), self.assertRaises(DatabaseError), transaction.atomic():
                DocumentChunk.objects.filter(pk=expected.pk).update(embedding=value)
        expected.refresh_from_db()
        self.assertEqual(expected.embedding, vector())
        self.assertEqual(self.search().status, RetrievalStatus.SUCCESS)

    def test_database_failure_before_embedding_is_distinct_from_no_results(self):
        """Verify database failure before embedding is distinct from no results."""
        with patch('qa.retrieval._corpus_state', side_effect=DatabaseError('private SQL credentials')):
            outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.DATABASE_FAILURE)
        self.assertNotIn('private', outcome.message)
        self.fake.embed_batch.assert_not_called()

    def test_database_failure_during_search_is_controlled_and_preserves_data(self):
        """Verify database failure during search is controlled and preserves data."""
        expected = chunk(source())
        with patch('qa.retrieval._search', side_effect=DatabaseError('private SQL credentials')):
            outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.DATABASE_FAILURE)
        expected.refresh_from_db()
        self.assertEqual(expected.embedding, vector())

    def test_real_sql_error_is_contained_in_a_savepoint(self):
        """Verify real sql error is contained in a savepoint."""
        chunk(source())
        original = connection.cursor
        def failing_eligible():
            """Inject a SQL failure inside retrieval to verify savepoint-safe error
            handling.
            """
            with original() as cursor:
                cursor.execute('SELECT curriculumai_missing_phase12_column')
        with patch('qa.retrieval._eligible_chunks', side_effect=failing_eligible):
            self.assertEqual(self.search().status, RetrievalStatus.DATABASE_FAILURE)
        self.assertEqual(DocumentChunk.objects.count(), 1)
        self.assertEqual(self.search().status, RetrievalStatus.SUCCESS)

    def test_malformed_stored_metadata_is_a_controlled_data_failure(self):
        """Verify malformed stored metadata is a controlled data failure."""
        chunk(source(), metadata=['not the Phase 9 metadata contract'])
        outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.INVALID_STORED_DATA)
        self.assertEqual(outcome.results, ())

    def test_unexpected_internal_failure_does_not_leak_details(self):
        """Verify unexpected internal failure does not leak details."""
        with patch('qa.retrieval._corpus_state', side_effect=RuntimeError('private source content')):
            outcome = self.search()
        self.assertEqual(outcome.status, RetrievalStatus.RETRIEVAL_FAILURE)
        self.assertNotIn('private', outcome.message)


@override_settings(OPENAI_API_KEY='unit-test-placeholder', EMBEDDING_MODEL=EMBEDDING_MODEL_ID,
                   RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class RetrievalAdapterTests(TestCase):
    """Regression scenarios for Retrieval Adapter Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated RetrievalAdapterTests fixtures for repeatable regression
        checks.
        """
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI')
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.client = self.sdk.return_value.__enter__.return_value
        self.client.embeddings.create.return_value = SimpleNamespace(
            model=EMBEDDING_MODEL_ID, data=[SimpleNamespace(index=0, embedding=vector())])
        chunk(source())

    def test_default_provider_reuses_phase10_sdk_contract_with_no_query_storage(self):
        """Verify default provider reuses phase10 sdk contract with no query storage."""
        result = retrieve('Explain Scala pattern matching.')
        self.assertEqual(result.status, RetrievalStatus.SUCCESS)
        self.client.embeddings.create.assert_called_once_with(
            model=EMBEDDING_MODEL_ID, input=['Explain Scala pattern matching.'],
            dimensions=1536, encoding_format='float',
        )
        self.client.chat.completions.create.assert_not_called()
        self.assertEqual(DocumentChunk.objects.count(), 1)

    @override_settings(OPENAI_API_KEY='')
    def test_missing_provider_configuration_is_controlled(self):
        """Verify missing provider configuration is controlled."""
        self.assertEqual(retrieve('Explain Scala pattern matching.').status, RetrievalStatus.CONFIGURATION_ERROR)
        self.sdk.assert_not_called()

    def test_real_adapter_failure_is_mocked_and_returns_safe_outcome(self):
        """Verify real adapter failure is mocked and returns safe outcome."""
        self.client.embeddings.create.side_effect = TimeoutError('unit-test-placeholder and private payload')
        result = retrieve('Explain Scala pattern matching.')
        self.assertEqual(result.status, RetrievalStatus.EMBEDDING_FAILURE)
        self.assertNotIn('unit-test-placeholder', result.message)
        self.assertNotIn('private', result.message)
