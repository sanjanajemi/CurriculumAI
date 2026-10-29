"""Code-preserving cleaning, chunk overlap/location mapping and atomic replacement."""
from dataclasses import replace
import json
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from chat.models import Citation, Conversation, Message
from knowledge.cleaning import clean_text
from knowledge.chunking import ChunkingError, build_chunks
from knowledge.chunking_config import ChunkingConfig, DEFAULT_CHUNKING_CONFIG
from knowledge.chunk_storage import store_chunks
from knowledge.extraction import ExtractedContent, ExtractedSegment, extract_source
from knowledge.models import DocumentChunk, KnowledgeSource
from test.thesis_verification.shared.knowledge.test_extraction import docx_bytes, file_source, pdf_bytes, pptx_bytes


def content(*segments, source=None, source_type='DOCX', metadata=None):
    """Construct a structured extracted-content fixture for cleaning/chunking checks."""
    return ExtractedContent(
        source_id=str(source.pk) if source else str(uuid.UUID(int=1)),
        source_type=source.source_type if source else source_type,
        title=source.title if source else 'Scala lecture',
        original_filename=source.original_filename if source else 'lecture.docx',
        source_url=source.source_url if source else '',
        segments=tuple(segment if isinstance(segment, ExtractedSegment) else ExtractedSegment(segment)
                       for segment in segments), metadata=metadata or {},
    )


class CleaningTests(SimpleTestCase):
    pass







class ChunkingTests(SimpleTestCase):
    pass
















class ChunkStorageTests(TestCase):
    def setUp(self):
        self.source = KnowledgeSource.objects.create(
            title='Scala lecture', source_type='PDF', file='knowledge_sources/fixture.pdf',
            original_filename='lecture.pdf')
        self.config = ChunkingConfig(size_chars=10, overlap_chars=2)












# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
