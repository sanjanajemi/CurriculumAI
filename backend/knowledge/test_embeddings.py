"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings

from chat.models import Citation, Conversation, Message
from .embedding_config import (
    EMBEDDING_BATCH_SIZE, EMBEDDING_DIMENSIONS, EMBEDDING_MAX_CHUNKS_PER_CALL,
    EMBEDDING_MAX_INPUT_BYTES, EMBEDDING_MODEL_ID,
)
from .embeddings import EmbeddingError, embed_chunk, embed_source_chunks, embed_texts
from .embeddings.openai_provider import OpenAIEmbeddingProvider
from .models import DocumentChunk, KnowledgeSource


def vector(value=0.25):
    """Build a deterministic vector fixture for dimension, storage or ranking checks."""
    return [value] * EMBEDDING_DIMENSIONS


def provider(value=0.25):
    """Return an injected provider fixture so tests make no paid external call."""
    result = Mock(model=EMBEDDING_MODEL_ID)
    result.embed_batch.side_effect = lambda texts: [vector(value) for text in texts]
    return result


def response(*items, model=EMBEDDING_MODEL_ID):
    """Construct controlled SDK/HTTP response data for adapter validation."""
    return SimpleNamespace(model=model, data=[
        SimpleNamespace(index=index, embedding=values) for index, values in items
    ])


@override_settings(OPENAI_API_KEY='unit-test-placeholder', EMBEDDING_MODEL=EMBEDDING_MODEL_ID)
class OpenAIEmbeddingProviderTests(SimpleTestCase):
    """Regression scenarios for Open AIEmbedding Provider Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_missing_or_malformed_configuration_is_controlled(self):
        """Reject missing/non-string key/model settings before constructing an SDK client."""
        for key, model in (('', EMBEDDING_MODEL_ID), ('test-placeholder', ''),
                           (None, EMBEDDING_MODEL_ID), ('test-placeholder', None),
                           ('test-placeholder', 'unsupported-model')):
            with self.subTest(model=model), override_settings(OPENAI_API_KEY=key, EMBEDDING_MODEL=model):
                with self.assertRaises(EmbeddingError) as caught:
                    OpenAIEmbeddingProvider()
                self.assertEqual(caught.exception.code, 'CONFIGURATION')
                self.sdk.assert_not_called()

    def setUp(self):
        """Prepare isolated OpenAIEmbeddingProviderTests fixtures for repeatable regression
        checks.
        """
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI')
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.client = self.sdk.return_value.__enter__.return_value
        self.client.embeddings.create.return_value = response((0, vector()))

    def test_sdk_request_uses_environment_configuration_and_fixed_dimensions(self):
        """Verify sdk request uses environment configuration and fixed dimensions."""
        result = OpenAIEmbeddingProvider().embed_batch(['val x = 1'])
        self.assertEqual(result, [vector()])
        self.sdk.assert_called_once_with(
            api_key='unit-test-placeholder', base_url='https://api.openai.com/v1',
            timeout=30, max_retries=2,
        )
        self.client.embeddings.create.assert_called_once_with(
            model=EMBEDDING_MODEL_ID, input=['val x = 1'], dimensions=1536, encoding_format='float',
        )
        self.sdk.return_value.__exit__.assert_called_once()

    def test_unordered_provider_response_restores_input_order(self):
        """Verify unordered provider response restores input order."""
        self.client.embeddings.create.return_value = response((1, vector(0.5)), (0, vector(0.25)))
        self.assertEqual(OpenAIEmbeddingProvider().embed_batch(['First', 'Second']),
                         [vector(0.25), vector(0.5)])

    def test_missing_key_or_unsupported_model_is_rejected_before_sdk_call(self):
        """Verify missing key or unsupported model is rejected before sdk call."""
        for key, model in (('', EMBEDDING_MODEL_ID), ('   ', EMBEDDING_MODEL_ID),
                           ('unit-test-placeholder', ''), ('unit-test-placeholder', 'text-embedding-3-large')):
            with self.subTest(model=model), override_settings(OPENAI_API_KEY=key, EMBEDDING_MODEL=model):
                with self.assertRaises(EmbeddingError) as caught:
                    OpenAIEmbeddingProvider()
                self.assertEqual(caught.exception.code, 'CONFIGURATION')
        self.sdk.assert_not_called()

    def test_provider_exception_is_controlled_and_does_not_expose_credentials(self):
        """Verify provider exception is controlled and does not expose credentials."""
        for failure in (TimeoutError('unit-test-placeholder'), RuntimeError('private request details')):
            self.client.embeddings.create.side_effect = failure
            with self.assertRaises(EmbeddingError) as caught:
                OpenAIEmbeddingProvider().embed_batch(['Text'])
            self.assertEqual(caught.exception.code, 'PROVIDER_FAILED')
            self.assertNotIn('unit-test-placeholder', str(caught.exception))
            self.assertNotIn('private', str(caught.exception))
            self.assertTrue(caught.exception.__suppress_context__)

    def test_sdk_initialization_failure_is_controlled(self):
        """Verify sdk initialization failure is controlled."""
        self.sdk.side_effect = RuntimeError('private configuration')
        with self.assertRaises(EmbeddingError) as caught:
            OpenAIEmbeddingProvider().embed_batch(['Text'])
        self.assertEqual(caught.exception.code, 'PROVIDER_FAILED')

    def test_malformed_response_indices_count_model_and_structure_rejected(self):
        """Verify malformed response indices count model and structure rejected."""
        invalid = [response(), response((0, vector()), (0, vector())),
                   response((-1, vector())), response((1, vector())),
                   response((True, vector())), response(('0', vector())),
                   response((0, vector()), model='unexpected-model'), object()]
        for value in invalid:
            with self.subTest(response_type=type(value).__name__):
                self.client.embeddings.create.return_value = value
                with self.assertRaises(EmbeddingError) as caught:
                    OpenAIEmbeddingProvider().embed_batch(['Text'])
                self.assertEqual(caught.exception.code, 'INVALID_RESPONSE')

    def test_wrong_dimensions_and_nonfinite_or_nonnumeric_values_rejected(self):
        """Verify wrong dimensions and nonfinite or nonnumeric values rejected."""
        invalid = [[], vector()[:-1], vector() + [1.0], None]
        invalid.extend([[value] + vector()[1:] for value in (float('nan'), float('inf'),
                        -float('inf'), 1e100, True, '0.25', None)])
        for values in invalid:
            self.client.embeddings.create.return_value = response((0, values))
            with self.assertRaises(EmbeddingError) as caught:
                OpenAIEmbeddingProvider().embed_batch(['Text'])
            self.assertEqual(caught.exception.code, 'INVALID_RESPONSE')

    def test_invalid_text_or_oversized_direct_batch_does_not_call_sdk(self):
        """Verify invalid text or oversized direct batch does not call sdk."""
        for texts in ([], [''], ['  '], ['x' * (EMBEDDING_MAX_INPUT_BYTES + 1)],
                      ['Text'] * (EMBEDDING_BATCH_SIZE + 1)):
            with self.assertRaises(EmbeddingError):
                OpenAIEmbeddingProvider().embed_batch(texts)
        self.sdk.assert_not_called()


class EmbeddingBatchTests(SimpleTestCase):
    """Regression scenarios for Embedding Batch Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_batches_preserve_input_order_and_text(self):
        """Verify batches preserve input order and text."""
        texts = [f'val x{index} = {index}' for index in range(65)]
        fake = provider()
        vectors = embed_texts(texts, provider=fake)
        self.assertEqual(len(vectors), 65)
        batches = [call.args[0] for call in fake.embed_batch.call_args_list]
        self.assertEqual([len(batch) for batch in batches], [32, 32, 1])
        self.assertEqual([text for batch in batches for text in batch], texts)

    def test_all_text_is_validated_before_first_provider_request(self):
        """Verify all text is validated before first provider request."""
        fake = provider()
        for invalid in ('', ' \n', None, 12, '\ud800', 'λ' * 4096):
            with self.assertRaises(EmbeddingError) as caught:
                embed_texts(['Valid'] * 32 + [invalid], provider=fake)
            self.assertEqual(caught.exception.code, 'INVALID_TEXT')
        fake.embed_batch.assert_not_called()

    def test_utf8_byte_limit_accepts_boundary_without_truncating_text(self):
        """Verify utf8 byte limit accepts boundary without truncating text."""
        fake = provider()
        text = 'x' * EMBEDDING_MAX_INPUT_BYTES
        embed_texts([text], provider=fake)
        fake.embed_batch.assert_called_once_with([text])

    def test_empty_wrong_type_and_over_limit_requests_are_controlled(self):
        """Verify empty wrong type and over limit requests are controlled."""
        fake = provider()
        for texts in ([], 'Text', ['Text'] * (EMBEDDING_MAX_CHUNKS_PER_CALL + 1)):
            with self.assertRaises(EmbeddingError):
                embed_texts(texts, provider=fake)
        fake.embed_batch.assert_not_called()

    def test_wrong_provider_model_is_rejected(self):
        """Verify wrong provider model is rejected."""
        fake = provider()
        fake.model = 'different-model'
        with self.assertRaises(EmbeddingError) as caught:
            embed_texts(['Text'], provider=fake)
        self.assertEqual(caught.exception.code, 'CONFIGURATION')
        fake.embed_batch.assert_not_called()

    def test_business_service_validates_provider_results_independently(self):
        """Verify business service validates provider results independently."""
        fake = provider()
        for invalid in ([], [vector()[:-1]], [vector(), vector()], [None],
                        [[float('nan')] + vector()[1:]]):
            fake.embed_batch.side_effect = None
            fake.embed_batch.return_value = invalid
            with self.assertRaises(EmbeddingError) as caught:
                embed_texts(['Text'], provider=fake)
            self.assertEqual(caught.exception.code, 'INVALID_RESPONSE')

    def test_unexpected_provider_failure_does_not_expose_exception_details(self):
        """Verify unexpected provider failure does not expose exception details."""
        fake = provider()
        fake.embed_batch.side_effect = RuntimeError('private key')
        with self.assertRaises(EmbeddingError) as caught:
            embed_texts(['Text'], provider=fake)
        self.assertEqual(caught.exception.code, 'PROVIDER_FAILED')
        self.assertNotIn('private', str(caught.exception))


class EmbeddingStorageTests(TestCase):
    """Regression scenarios for Embedding Storage Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        # Accidental adapter construction in these storage tests cannot use the network.
        """Prepare isolated EmbeddingStorageTests fixtures for repeatable regression
        checks.
        """
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI',
                               side_effect=AssertionError('External calls forbidden in storage tests'))
        self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.source = KnowledgeSource.objects.create(title='Scala', source_type='PDF', file='fixture.pdf')
        self.chunks = [DocumentChunk.objects.create(
            source=self.source, chunk_index=index, text=f'val x = {index}',
            page_number=index + 1, locator=f'Page {index + 1}', metadata={'heading': 'Values'},
        ) for index in range(2)]

    def seed_vectors(self, value=0.5):
        """Store known fixture embeddings so failed re-embedding can be checked for
        preservation.
        """
        DocumentChunk.objects.filter(source=self.source).update(
            embedding=vector(value), embedding_model=EMBEDDING_MODEL_ID)

    def assert_vectors(self, value):
        """Check fixture vectors against the expected preserved/replaced values."""
        for chunk in DocumentChunk.objects.filter(source=self.source):
            self.assertEqual(list(chunk.embedding), vector(value))
            self.assertEqual(chunk.embedding_model, EMBEDDING_MODEL_ID)

    def test_pgvector_roundtrip_dimensions_type_and_extension(self):
        """Verify pgvector roundtrip dimensions type and extension."""
        result = embed_source_chunks(self.source, provider=provider())
        self.assertEqual([chunk.pk for chunk in result], [chunk.pk for chunk in self.chunks])
        self.assert_vectors(0.25)
        with connection.cursor() as cursor:
            cursor.execute('SELECT vector_dims(embedding) FROM knowledge_documentchunk WHERE source_id = %s',
                           [self.source.pk])
            self.assertEqual(cursor.fetchall(), [(1536,), (1536,)])
            cursor.execute("SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
                           "WHERE attrelid = 'knowledge_documentchunk'::regclass AND attname = 'embedding'")
            self.assertEqual(cursor.fetchone(), ('vector(1536)',))
            cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            self.assertIsNotNone(cursor.fetchone())

    def test_reembedding_single_chunk_preserves_identity_text_metadata_and_other_chunk(self):
        """Verify reembedding single chunk preserves identity text metadata and other
        chunk.
        """
        self.seed_vectors()
        before = DocumentChunk.objects.values().get(pk=self.chunks[0].pk)
        result = embed_chunk(self.chunks[0], provider=provider(0.75))
        after = DocumentChunk.objects.values().get(pk=result.pk)
        for key in before.keys() - {'embedding', 'embedding_model'}:
            self.assertEqual(before[key], after[key])
        self.assertEqual(list(after['embedding']), vector(0.75))
        self.chunks[1].refresh_from_db()
        self.assertEqual(list(self.chunks[1].embedding), vector(0.5))
        self.assertEqual(DocumentChunk.objects.count(), 2)

    def test_source_status_stage_timestamps_and_metadata_are_unchanged(self):
        """Verify source status stage timestamps and metadata are unchanged."""
        before = KnowledgeSource.objects.values().get(pk=self.source.pk)
        embed_source_chunks(self.source, provider=provider())
        self.assertEqual(KnowledgeSource.objects.values().get(pk=self.source.pk), before)
        self.assertEqual(before['status'], 'QUEUED')

    @override_settings(OPENAI_API_KEY='unit-test-placeholder', EMBEDDING_MODEL=EMBEDDING_MODEL_ID)
    def test_default_openai_adapter_is_used_with_mocked_sdk_and_real_storage(self):
        """Verify default openai adapter is used with mocked sdk and real storage."""
        with patch('knowledge.embeddings.openai_provider.OpenAI') as sdk:
            client = sdk.return_value.__enter__.return_value
            client.embeddings.create.return_value = response((0, vector()), (1, vector(0.5)))
            updated = embed_source_chunks(self.source)
            client.embeddings.create.assert_called_once_with(
                model=EMBEDDING_MODEL_ID, input=[chunk.text for chunk in self.chunks],
                dimensions=1536, encoding_format='float',
            )
        self.assertEqual([chunk.pk for chunk in updated], [chunk.pk for chunk in self.chunks])
        self.chunks[0].refresh_from_db()
        self.chunks[1].refresh_from_db()
        self.assertEqual(list(self.chunks[0].embedding), vector())
        self.assertEqual(list(self.chunks[1].embedding), vector(0.5))

    def test_failed_provider_preserves_all_previous_vectors(self):
        """Verify failed provider preserves all previous vectors."""
        self.seed_vectors()
        fake = provider()
        fake.embed_batch.side_effect = EmbeddingError('PROVIDER_FAILED')
        with self.assertRaises(EmbeddingError):
            embed_source_chunks(self.source, provider=fake)
        self.assert_vectors(0.5)

    def test_malformed_provider_vector_preserves_existing_embedding(self):
        """Verify malformed provider vector preserves existing embedding."""
        self.seed_vectors()
        fake = provider()
        fake.embed_batch.side_effect = None
        fake.embed_batch.return_value = [vector()[:-1]]
        with self.assertRaises(EmbeddingError) as caught:
            embed_chunk(self.chunks[0], provider=fake)
        self.assertEqual(caught.exception.code, 'INVALID_RESPONSE')
        self.assert_vectors(0.5)

    def test_later_batch_failure_performs_no_partial_writes(self):
        """Verify later batch failure performs no partial writes."""
        DocumentChunk.objects.bulk_create([DocumentChunk(source=self.source, chunk_index=index, text='Scala')
                                          for index in range(2, 35)])
        self.seed_vectors()
        fake = provider()
        fake.embed_batch.side_effect = [[vector()] * 32, EmbeddingError('PROVIDER_FAILED')]
        with self.assertRaises(EmbeddingError):
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(fake.embed_batch.call_count, 2)
        self.assert_vectors(0.5)

    def test_write_failure_rolls_back_vectors_already_written_in_transaction(self):
        """Verify write failure rolls back vectors already written in transaction."""
        self.seed_vectors()
        original = DocumentChunk.objects.bulk_update

        def fail_after_write(*args, **kwargs):
            """Inject a controlled callback for the write failure rolls back vectors
            already written in transaction scenario.
            """
            original(*args, **kwargs)
            raise DatabaseError('private database details')

        with patch('knowledge.embeddings.service.DocumentChunk.objects.bulk_update', side_effect=fail_after_write):
            with self.assertRaises(EmbeddingError) as caught:
                embed_source_chunks(self.source, provider=provider())
        self.assertEqual(caught.exception.code, 'STORAGE_FAILED')
        self.assertNotIn('private', str(caught.exception))
        self.assert_vectors(0.5)

    def test_text_changed_during_provider_call_cannot_receive_stale_vector(self):
        """Verify text changed during provider call cannot receive stale vector."""
        self.seed_vectors()
        fake = provider()

        def change_text(texts):
            """Inject a controlled callback for the text changed during provider call
            cannot receive stale vector scenario.
            """
            DocumentChunk.objects.filter(pk=self.chunks[0].pk).update(text='Changed Scala text')
            return [vector() for text in texts]

        fake.embed_batch.side_effect = change_text
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'STALE_CHUNKS')
        self.assert_vectors(0.5)

    def test_chunk_replacement_during_provider_call_is_detected(self):
        """Verify chunk replacement during provider call is detected."""
        fake = provider()

        def replace_chunks(texts):
            """Inject a controlled callback for the chunk replacement during provider call
            is detected scenario.
            """
            self.chunks[0].delete()
            DocumentChunk.objects.create(source=self.source, chunk_index=0, text='val x = 0')
            return [vector() for text in texts]

        fake.embed_batch.side_effect = replace_chunks
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'STALE_CHUNKS')
        self.assertTrue(all(chunk.embedding is None for chunk in self.source.chunks.all()))

    def test_new_chunk_added_during_provider_call_is_detected(self):
        """Verify new chunk added during provider call is detected."""
        fake = provider()

        def add_chunk(texts):
            """Inject a controlled callback for the new chunk added during provider call is
            detected scenario.
            """
            DocumentChunk.objects.create(source=self.source, chunk_index=2, text='New text')
            return [vector() for text in texts]

        fake.embed_batch.side_effect = add_chunk
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'STALE_CHUNKS')
        self.assertTrue(all(chunk.embedding is None for chunk in self.source.chunks.all()))

    def test_source_identity_changed_during_provider_call_is_detected(self):
        """Verify source identity changed during provider call is detected."""
        fake = provider()

        def change_source(texts):
            """Inject a controlled callback for the source identity changed during provider
            call is detected scenario.
            """
            KnowledgeSource.objects.filter(pk=self.source.pk).update(file='replacement.pdf')
            return [vector() for text in texts]

        fake.embed_batch.side_effect = change_source
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'STALE_CHUNKS')

    def test_missing_source_chunk_and_empty_source_do_not_call_provider(self):
        """Verify missing source chunk and empty source do not call provider."""
        fake = provider()
        self.chunks[0].delete()
        with self.assertRaises(EmbeddingError):
            embed_chunk(self.chunks[0], provider=fake)
        self.source.chunks.all().delete()
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'EMPTY_CHUNKS')
        source_id = self.source.pk
        self.source.delete()
        missing = KnowledgeSource(pk=source_id)
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(missing, provider=fake)
        self.assertEqual(caught.exception.code, 'SOURCE_NOT_FOUND')
        fake.embed_batch.assert_not_called()

    def test_indexed_and_pending_deletion_sources_are_rejected_before_provider(self):
        """Verify indexed and pending deletion sources are rejected before provider."""
        fake = provider()
        for status in ('INDEXED', 'PENDING_DELETION'):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(status=status)
            with self.assertRaises(EmbeddingError) as caught:
                embed_source_chunks(self.source, provider=fake)
            self.assertEqual(caught.exception.code, 'SOURCE_STATE')
        fake.embed_batch.assert_not_called()

    def test_deletion_state_changed_during_provider_call_preserves_vectors(self):
        """Verify deletion state changed during provider call preserves vectors."""
        self.seed_vectors()
        fake = provider()

        def mark_deletion(texts):
            """Inject a controlled callback for the deletion state changed during provider
            call preserves vectors scenario.
            """
            KnowledgeSource.objects.filter(pk=self.source.pk).update(status='PENDING_DELETION')
            return [vector() for text in texts]

        fake.embed_batch.side_effect = mark_deletion
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(self.source, provider=fake)
        self.assertEqual(caught.exception.code, 'SOURCE_STATE')
        self.assert_vectors(0.5)

    def test_citation_link_survives_reembedding(self):
        """Verify citation link survives reembedding."""
        user = get_user_model().objects.create_user('embedding-test@example.org')
        conversation = Conversation.objects.create(owner=user, title_ciphertext=b'opaque-title')
        message = Message.objects.create(conversation=conversation, sequence=0, role='ASSISTANT',
                                         tier='TIER_1', content_ciphertext=b'opaque-message')
        citation = Citation.objects.create(message=message, source=self.source, chunk=self.chunks[0],
            position=0, source_identifier_snapshot=self.source.pk, source_title_snapshot='Scala',
            source_type_snapshot='PDF', page_number_snapshot=1)
        embed_chunk(self.chunks[0], provider=provider())
        citation.refresh_from_db()
        self.assertEqual(citation.chunk_id, self.chunks[0].pk)
        self.assertEqual(citation.page_number_snapshot, 1)

    def test_database_rejects_wrong_vector_dimensions(self):
        """Verify database rejects wrong vector dimensions."""
        with self.assertRaises(DatabaseError), transaction.atomic():
            DocumentChunk.objects.filter(pk=self.chunks[0].pk).update(
                embedding=[0.25, 0.5], embedding_model=EMBEDDING_MODEL_ID)
        self.chunks[0].refresh_from_db()
        self.assertIsNone(self.chunks[0].embedding)

    def test_database_rejects_inconsistent_model_vector_pairs(self):
        """Verify database rejects inconsistent model vector pairs."""
        for values, model in ((None, EMBEDDING_MODEL_ID), (vector(), ''), (vector(), 'wrong-model')):
            with self.assertRaises(IntegrityError), transaction.atomic():
                DocumentChunk.objects.filter(pk=self.chunks[0].pk).update(embedding=values, embedding_model=model)
        self.chunks[0].refresh_from_db()
        self.assertIsNone(self.chunks[0].embedding)

    def test_source_deletion_cascades_to_vector_rows(self):
        """Verify source deletion cascades to vector rows."""
        embed_source_chunks(self.source, provider=provider())
        chunk_ids = [chunk.pk for chunk in self.chunks]
        self.source.delete()
        self.assertFalse(DocumentChunk.objects.filter(pk__in=chunk_ids).exists())
