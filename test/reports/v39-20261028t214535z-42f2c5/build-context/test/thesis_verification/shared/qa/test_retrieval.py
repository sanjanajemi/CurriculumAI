"""Exact pgvector ranking and structured failure outcomes using mocked embeddings."""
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
from qa.retrieval import RetrievalStatus, retrieve
from qa.retrieval_config import DEFAULT_TOP_K, MAX_TOP_K, RetrievalConfig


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
    pass






@override_settings(RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class RetrievalTests(TestCase):
    def setUp(self):
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI',
                               side_effect=AssertionError('Real OpenAI is forbidden in retrieval tests.'))
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.fake = provider()

    def search(self, **kwargs):
        """Run semantic retrieval over isolated vectors with a mocked embedding provider."""
        return retrieve('What is pattern matching in Scala?', provider=self.fake, **kwargs)


































@override_settings(OPENAI_API_KEY='unit-test-placeholder', EMBEDDING_MODEL=EMBEDDING_MODEL_ID,
                   RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class RetrievalAdapterTests(TestCase):
    def setUp(self):
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI')
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.client = self.sdk.return_value.__enter__.return_value
        self.client.embeddings.create.return_value = SimpleNamespace(
            model=EMBEDDING_MODEL_ID, data=[SimpleNamespace(index=0, embedding=vector())])
        chunk(source())





# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
