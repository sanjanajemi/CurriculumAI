"""Binary duplicate API, storage, concurrency and staged legacy migration regressions.

All files/database records are isolated fixtures; no ingestion or provider is run.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, connection, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from knowledge import services, deletion
from knowledge.file_identity import HASH_READ_BYTES, stream_sha256
from knowledge.models import KnowledgeSource, DocumentChunk
from test.thesis_verification.shared.knowledge.test_uploads import sample_file

PDF = b'%PDF-1.7\nBinary identity fixture\n%%EOF'


class BinaryHashTests(SimpleTestCase):
    """Hash bounded blocks and reset the upload position for downstream storage."""



class DuplicateApiTests(TransactionTestCase):
    """Public contract and all statuses share the trusted binary reservation."""
    def setUp(self):
        """Create administrator, private test storage and explicit no-provider guards."""
        parent = Path(settings.BASE_DIR) / 'media'
        parent.mkdir(exist_ok=True)
        directory = TemporaryDirectory(prefix='duplicate-tests-', dir=parent)
        self.addCleanup(directory.cleanup)
        override = override_settings(MEDIA_ROOT=Path(directory.name))
        override.enable(); self.addCleanup(override.disable)
        self.admin = get_user_model().objects.create_superuser('duplicate-admin@example.com')
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.admin)
        for target in ('knowledge.embeddings.openai_provider.OpenAI', 'qa.generation.openai_provider.OpenAI',
                       'knowledge.ingestion.IngestionWorker.run', 'knowledge.extraction.extract_source'):
            guard = patch(target, side_effect=AssertionError('No ingestion/provider permitted'))
            mock = guard.start(); self.addCleanup(guard.stop); self.addCleanup(mock.assert_not_called)

    def upload(self, name='lecture.pdf', data=PDF, **fields):
        """Submit a real multipart fixture through session and CSRF validation."""
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        return self.client.post('/api/knowledge/sources/upload/', {
            'file': SimpleUploadedFile(name, data), **fields,
        }, format='multipart', HTTP_X_CSRFTOKEN=token)

    def assert_duplicate(self, response, count=1, chunk_count=0):
        """Verify rejection has no source, chunk, queued-work or file side effects."""
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'code': 'DUPLICATE_SOURCE', 'detail': 'This file has already been uploaded.'})
        self.assertEqual(KnowledgeSource.objects.count(), count)
        self.assertEqual(DocumentChunk.objects.count(), chunk_count)
        self.assertEqual(len([p for p in Path(settings.MEDIA_ROOT).rglob('*') if p.is_file()]), count)













class DuplicateConcurrencyTests(TransactionTestCase):
    """Different administrators race on the database reservation, not an account lock."""


class LegacyHashMigrationTests(TransactionTestCase):
    """Exercise the real migration graph against duplicate legacy files, never live data."""


# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
