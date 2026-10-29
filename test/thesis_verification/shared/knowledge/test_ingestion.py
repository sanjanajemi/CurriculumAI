"""Isolated queue, stage, lock and recovery regressions with provider/fetch guards."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from importlib import import_module
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management import call_command, CommandError
from django.db import connection, connections, IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from knowledge import ingestion, services
from knowledge.embeddings import EmbeddingError
from knowledge.extraction import ExtractedContent, ExtractedSegment, ExtractionError
from knowledge.ingestion import IngestionWorker, QueueResult
from knowledge.ingestion_lock import QueueError, QueueLock
from knowledge.ingestion_config import INGESTION_LOCK_KEYS
from knowledge.models import DocumentChunk, KnowledgeSource
from test.thesis_verification.shared.knowledge.test_embeddings import provider
from test.thesis_verification.shared.knowledge.test_extraction import docx_bytes, pdf_bytes, pptx_bytes


class IngestionPipelineTests(TestCase):
    def setUp(self):
        media = Path(settings.BASE_DIR) / 'media'
        media.mkdir(exist_ok=True)
        self.temp = TemporaryDirectory(prefix='ingestion-tests-', dir=media)
        assert Path(self.temp.name).resolve().is_relative_to(media.resolve())
        self.addCleanup(self.temp.cleanup)
        override = override_settings(MEDIA_ROOT=self.temp.name)
        override.enable()
        self.addCleanup(override.disable)
        sdk = patch('knowledge.embeddings.openai_provider.OpenAI',
                    side_effect=AssertionError('No real OpenAI calls permitted'))
        sdk.start()
        self.addCleanup(sdk.stop)
        fetch = patch('knowledge.extraction.web.fetch_page',
                      side_effect=AssertionError('No real website fetches permitted'))
        fetch.start()
        self.addCleanup(fetch.stop)

    def source(self, kind='PDF', data=None, **values):
        """Create a source fixture with the selected lifecycle state for this scenario."""
        if kind == 'WEBSITE':
            return KnowledgeSource.objects.create(title='Scala page', source_type=kind,
                source_url='https://example.org/scala', **values)
        if data is None:
            data = {'PDF': lambda: pdf_bytes(['Scala   values', 'val x = 1']),
                    'PPTX': pptx_bytes, 'DOCX': docx_bytes}[kind]()
        source = KnowledgeSource(title='Scala lecture', source_type=kind,
                                 original_filename=f'lecture.{kind.lower()}', **values)
        source.file.save(f'{uuid.uuid4().hex}.{kind.lower()}', ContentFile(data), save=False)
        source.save()
        return source































class IngestionLockTests(TestCase):
    pass



class IngestionRetryTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user('ingestion-admin@example.org', is_staff=True)
        self.student = get_user_model().objects.create_user('ingestion-student@example.org')
        self.source = KnowledgeSource.objects.create(title='Scala', source_type='WEBSITE',
            source_url='https://example.org', status='FAILED', current_stage='TEXT_EXTRACTION',
            failed_stage='TEXT_EXTRACTION', error_message='Safe failure',
            processing_started_at=timezone.now(), processing_completed_at=timezone.now())
        self.url = f'/api/knowledge/sources/{self.source.pk}/retry/'
        self.client = APIClient()







class IngestionCommandTests(SimpleTestCase):
    pass





class IngestionCommitTests(unittest.TestCase):
    """Autocommit/real-thread evidence without TestCase rollback or database flush.

    These tests create and delete only their own UUID-tagged website-source fixtures.
    The existing verification wrapper still guards empty application tables.
    """
    def setUp(self):
        self.assertFalse(connection.in_atomic_block)
        self.source_ids = []
        self.observer = connection.copy(alias='ingestion-commit-observer')
        self.addCleanup(self.observer.close)
        self.addCleanup(lambda: KnowledgeSource.objects.filter(pk__in=self.source_ids).delete())



# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
