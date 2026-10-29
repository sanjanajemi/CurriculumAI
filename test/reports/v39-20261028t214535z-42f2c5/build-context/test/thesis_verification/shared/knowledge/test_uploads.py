"""Administrator file/URL registration, validation and private metadata responses."""

import io
import tempfile
import uuid
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.core.files.uploadhandler import StopUpload
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from knowledge import services
from knowledge.models import DocumentChunk, KnowledgeSource
from knowledge.upload_handlers import SingleSourceUploadHandler
from knowledge.validation import InvalidSourceInput, safe_filename, validate_upload, validate_website_url


def office_bytes(main_part):
    """Build a minimal Office ZIP-package fixture for upload format validation."""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr(main_part, '<Document/>')
    return stream.getvalue()


def sample_file(name='lecture.pdf'):
    """Wrap controlled file bytes as a Django upload fixture."""
    extension = Path(name).suffix.lower()
    data = (b'%PDF-1.7\nPhase 7 upload fixture\n%%EOF' if extension == '.pdf'
            else office_bytes('word/document.xml' if extension == '.docx' else 'ppt/presentation.xml'))
    return SimpleUploadedFile(name, data, content_type='application/octet-stream')


class SourceValidationTests(SimpleTestCase):
    pass









class SourceUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        """Prepare isolated SourceUploadTests fixtures for repeatable regression checks."""
        User = get_user_model()
        cls.admin = User.objects.create_superuser('upload-admin@example.com')
        cls.staff = User.objects.create_user('upload-staff@example.com', is_staff=True)
        cls.student = User.objects.create_user('upload-student@example.com')
        cls.disabled = User.objects.create_user('upload-disabled@example.com', is_staff=True, is_active=False)

    def setUp(self):
        # Use disposable backend media independently of this test module's location.
        parent = Path(settings.BASE_DIR) / 'media'
        parent.mkdir(exist_ok=True)
        self.directory = tempfile.TemporaryDirectory(prefix='phase7-tests-', dir=parent)
        root = Path(self.directory.name).resolve()
        self.assertTrue(root.is_relative_to(parent.resolve()))
        (root / 'tmp').mkdir()
        self.addCleanup(self.directory.cleanup)
        override = override_settings(MEDIA_ROOT=root / 'stored', FILE_UPLOAD_TEMP_DIR=root / 'tmp')
        override.enable()
        self.addCleanup(override.disable)
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.admin)

    def mutate(self, path, data, *, client=None, format='json', method='post', **headers):
        """Send a session/CSRF-aware API mutation with controlled fixture input."""
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return getattr(client, method)(path, data, format=format, HTTP_X_CSRFTOKEN=token, **headers)

    def upload(self, file=None, **extra):
        """Send a single source upload using the test client's administrator session."""
        return self.mutate('/api/knowledge/sources/upload/', {'file': file or sample_file(), **extra}, format='multipart')

    def stored_files(self):
        """Inspect only the isolated upload-test storage to verify cleanup/integrity."""
        root = Path(settings.MEDIA_ROOT)
        return [path for path in root.rglob('*') if path.is_file()] if root.exists() else []

    def assert_queued(self, source):
        """Check that a registered source remains QUEUED with safe initial metadata."""
        self.assertEqual(source.status, 'QUEUED')
        self.assertEqual(source.current_stage, '')
        self.assertEqual(source.failed_stage, '')
        self.assertEqual(source.error_message, '')
        self.assertIsNone(source.processing_started_at)
        self.assertIsNone(source.processing_completed_at)
        self.assertFalse(source.chunks.exists())
























# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
