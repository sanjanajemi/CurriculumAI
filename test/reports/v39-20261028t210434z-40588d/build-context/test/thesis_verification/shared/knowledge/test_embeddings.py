"""Mocked embedding transport, vector validation and stale-safe atomic persistence."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase, override_settings

from chat.models import Citation, Conversation, Message
from knowledge.embedding_config import (
    EMBEDDING_BATCH_SIZE, EMBEDDING_DIMENSIONS, EMBEDDING_MAX_CHUNKS_PER_CALL,
    EMBEDDING_MAX_INPUT_BYTES, EMBEDDING_MODEL_ID,
)
from knowledge.embeddings import EmbeddingError, embed_chunk, embed_source_chunks, embed_texts
from knowledge.embeddings.openai_provider import OpenAIEmbeddingProvider
from knowledge.models import DocumentChunk, KnowledgeSource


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

    def setUp(self):
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI')
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.client = self.sdk.return_value.__enter__.return_value
        self.client.embeddings.create.return_value = response((0, vector()))










class EmbeddingBatchTests(SimpleTestCase):
    pass








class EmbeddingStorageTests(TestCase):
    def setUp(self):
        # Accidental adapter construction in these storage tests cannot use the network.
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





















# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
