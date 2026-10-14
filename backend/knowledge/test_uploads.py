"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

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

from . import services
from .models import DocumentChunk, KnowledgeSource
from .upload_handlers import SingleSourceUploadHandler
from .validation import InvalidSourceInput, safe_filename, validate_upload, validate_website_url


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
    """Regression scenarios for Source Validation Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_public_http_https_domains_and_global_ip_literals_are_accepted_without_network(self):
        """Verify public http https domains and global ip literals are accepted without
        network.
        """
        with patch('socket.getaddrinfo', side_effect=AssertionError('No DNS permitted')):
            for url in ('https://example.com/scala?q=patterns#match', 'http://course.example.org/notes',
                        'https://8.8.8.8/', 'https://[2606:4700:4700::1111]/', 'https://example.com:443/',
                        'https://dansk-ø.example.org/scala'):
                self.assertEqual(validate_website_url(url), url)

    def test_malformed_urls_schemes_credentials_ports_and_whitespace_are_rejected(self):
        """Verify malformed urls schemes credentials ports and whitespace are rejected."""
        for url in ('', 'example.com', '//example.com', 'ftp://example.com', 'file:///etc/passwd',
                    'https:///example.com', 'https://example.com:bad/', 'https://example.com:8080/',
                    'https://user:password@example.com/', 'https://@example.com/',
                    'https://example.com/white space', 'https://example.com\\@127.0.0.1/',
                    'https://example.com/\nheader', 'https://[broken]/', 'https://example.com/' + 'a' * 2048):
            with self.subTest(url=url):
                with self.assertRaises(InvalidSourceInput):
                    validate_website_url(url)

    def test_obvious_local_internal_and_encoded_ip_destinations_are_rejected(self):
        """Verify obvious local internal and encoded ip destinations are rejected."""
        for host in ('localhost', 'localhost.', 'sub.localhost', 'server', 'machine.local', 'db.internal',
                     'home.lan', 'host.corp', 'router.home.arpa', 'metadata.google.internal',
                     '127.0.0.1', '127.0.0.1.', '10.1.2.3', '172.16.0.1', '192.168.1.1',
                     '169.254.169.254', '0.0.0.0', '100.64.0.1', '224.0.0.1', '255.255.255.255',
                     '2130706433', '0x7f000001', '127.1', '0177.0.0.1', '0x7f.0.0.1',
                     '[::1]', '[::]', '[fe80::1]', '[fc00::1]', '[::ffff:127.0.0.1]', '[ff02::1]',
                     '[::ffff:8.8.8.8]', '%31%32%37.0.0.1'):
            with self.subTest(host=host):
                with self.assertRaises(InvalidSourceInput):
                    validate_website_url('https://' + host + '/')

    def test_safe_filename_strips_paths_and_controls_and_preserves_supported_extension(self):
        """Verify safe filename strips paths and controls and preserves supported
        extension.
        """
        self.assertEqual(safe_filename(r'C:\private\..\Lecture.PDF'), 'Lecture.pdf')
        self.assertEqual(safe_filename('../../Lecture.docx'), 'Lecture.docx')
        self.assertEqual(safe_filename('Lecture\x00\u202e:question?.pptx'), 'Lecture___question_.pptx')
        self.assertLessEqual(len(safe_filename('x' * 300 + '.pdf')), 255)
        for name in ('lecture.exe', 'lecture.pdf.exe', 'lecture.doc', 'lecture.ppt', '.pdf', 'pdf', ''):
            with self.subTest(name=name):
                with self.assertRaises(InvalidSourceInput):
                    safe_filename(name)

    def test_content_markers_reject_mismatched_files_without_reading_office_xml(self):
        """Verify content markers reject mismatched files without reading office xml."""
        for name, data in (('notes.pdf', b'<html>not a PDF</html>'), ('notes.docx', b'not a ZIP'),
                           ('notes.pptx', office_bytes('word/document.xml')),
                           ('notes.docx', office_bytes('ppt/presentation.xml'))):
            with self.assertRaises(InvalidSourceInput):
                validate_upload(SimpleUploadedFile(name, data))
        pptx, docx = sample_file('notes.pptx'), sample_file('notes.docx')
        with patch.object(zipfile.ZipFile, 'open', side_effect=AssertionError('No extraction permitted')):
            self.assertEqual(validate_upload(pptx)[1], 'PPTX')
            self.assertEqual(validate_upload(docx)[1], 'DOCX')

    def test_file_size_exact_boundary_and_empty_files(self):
        """Accept all formats below/at 200 MiB using tiny bytes and synthetic size metadata."""
        limit = settings.KNOWLEDGE_MAX_FILE_BYTES
        self.assertEqual(limit, 209_715_200)
        for name, source_type in (('boundary.pdf', 'PDF'), ('boundary.pptx', 'PPTX'),
                                  ('boundary.docx', 'DOCX')):
            for size in (150 * 1024 * 1024, limit - 1, limit):
                with self.subTest(name=name, size=size):
                    tiny_file = sample_file(name)
                    upload = UploadedFile(file=tiny_file.file, name=name, size=size)
                    self.assertEqual(validate_upload(upload)[1], source_type)
            upload.size = limit + 1
            with self.assertRaises(InvalidSourceInput) as rejected:
                validate_upload(upload)
            self.assertIn('200 MB', rejected.exception.errors['file'][0])
        with self.assertRaises(InvalidSourceInput):
            validate_upload(SimpleUploadedFile('empty.pdf', b''))

    def test_streaming_limit_counts_actual_chunks_independent_of_declared_length(self):
        """Verify streaming limit counts actual chunks independent of declared length."""
        request = SimpleNamespace()
        handler = SingleSourceUploadHandler(request)
        handler.new_file('file', 'boundary.pdf', 'application/pdf', 1)
        chunk = b'x' * 65_536
        # Reuse one 64 KiB buffer: exercise the full byte counter without a large fixture.
        for index in range(settings.KNOWLEDGE_MAX_FILE_BYTES // len(chunk)):
            self.assertEqual(handler.receive_data_chunk(chunk, index * len(chunk)), chunk)
        self.assertEqual(handler.bytes_seen, 209_715_200)
        with self.assertRaises(StopUpload):
            handler.receive_data_chunk(b'x', handler.bytes_seen)
        self.assertEqual(request.knowledge_upload_error, 'too_large')

    def test_upload_handler_rejects_a_second_file_and_wrong_field_name(self):
        """Verify upload handler rejects a second file and wrong field name."""
        request = SimpleNamespace()
        handler = SingleSourceUploadHandler(request)
        handler.new_file('file', 'first.pdf', 'application/pdf', 10)
        with self.assertRaises(StopUpload):
            handler.new_file('file', 'second.pdf', 'application/pdf', 10)
        self.assertEqual(request.knowledge_upload_error, 'one_file')
        handler = SingleSourceUploadHandler(SimpleNamespace())
        with self.assertRaises(StopUpload):
            handler.new_file('other', 'first.pdf', 'application/pdf', 10)


class SourceUploadTests(TestCase):
    """Regression scenarios for Source Upload Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    @classmethod
    def setUpTestData(cls):
        """Prepare isolated SourceUploadTests fixtures for repeatable regression checks."""
        User = get_user_model()
        cls.admin = User.objects.create_superuser('upload-admin@example.com')
        cls.staff = User.objects.create_user('upload-staff@example.com', is_staff=True)
        cls.student = User.objects.create_user('upload-student@example.com')
        cls.disabled = User.objects.create_user('upload-disabled@example.com', is_staff=True, is_active=False)

    def setUp(self):
        # All persistent/temp test files stay inside this repository and are removed.
        """Prepare isolated SourceUploadTests fixtures for repeatable regression checks."""
        parent = Path(__file__).resolve().parent.parent / 'media'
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

    def test_admin_uploads_pdf(self):
        """Verify admin uploads pdf."""
        response = self.upload(title='Scala lecture')
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.source_type, 'PDF')
        self.assertEqual(source.title, 'Scala lecture')
        self.assertEqual(source.original_filename, 'lecture.pdf')
        self.assertEqual(source.uploaded_by_id, self.admin.pk)
        self.assertTrue(source.file.storage.exists(source.file.name))
        with source.file.open('rb') as stream:
            self.assertEqual(stream.read(), b'%PDF-1.7\nPhase 7 upload fixture\n%%EOF')
        self.assert_queued(source)

    def test_admin_uploads_pptx(self):
        """Verify admin uploads pptx."""
        response = self.upload(sample_file('Lecture.PPTX'))
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.source_type, 'PPTX')
        self.assertEqual(source.original_filename, 'Lecture.pptx')
        self.assertEqual(source.title, 'Lecture')
        self.assert_queued(source)

    def test_admin_uploads_docx(self):
        """Verify admin uploads docx."""
        response = self.upload(sample_file('lecture.docx'))
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.source_type, 'DOCX')
        self.assert_queued(source)

    def test_admin_registers_website_without_fetch_or_dns(self):
        """Verify admin registers website without fetch or dns."""
        with patch('socket.getaddrinfo', side_effect=AssertionError('No network permitted')):
            response = self.mutate('/api/knowledge/sources/website/', {'source_url': 'https://example.com/scala'})
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.source_type, 'WEBSITE')
        self.assertEqual(source.source_url, 'https://example.com/scala')
        self.assertEqual(source.title, 'example.com')
        self.assertFalse(source.file)
        self.assertEqual(self.stored_files(), [])
        self.assert_queued(source)

    def test_staff_administrators_can_manage_the_shared_source_list(self):
        """Verify staff administrators can manage the shared source list."""
        first = self.upload()
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.staff)
        response = self.mutate('/api/knowledge/sources/website/', {'title': 'Scala notes', 'source_url': 'https://example.org'}, client=client)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(client.get('/api/knowledge/sources/').json()['count'], 2)
        self.assertEqual(client.get(f"/api/knowledge/sources/{first.json()['id']}/").status_code, 200)

    def test_student_guest_and_disabled_admin_denied_all_endpoints(self):
        """Verify student guest and disabled admin denied all endpoints."""
        source = services.register_website(self.admin, 'https://example.com')
        for user in (self.student, self.disabled, None):
            client = APIClient(enforce_csrf_checks=True)
            if user is not None:
                client.force_login(user)
            self.assertEqual(client.get('/api/knowledge/sources/').status_code, 403)
            self.assertEqual(client.get(f'/api/knowledge/sources/{source.pk}/').status_code, 403)
            self.assertEqual(self.mutate('/api/knowledge/sources/website/', {'source_url': 'https://example.com'}, client=client).status_code, 403)
            self.assertEqual(self.mutate('/api/knowledge/sources/upload/', {'file': sample_file()}, client=client, format='multipart').status_code, 403)
        self.assertEqual(KnowledgeSource.objects.count(), 1)
        self.assertEqual(self.stored_files(), [])

    def test_missing_empty_unsupported_and_mismatched_files_rejected(self):
        """Verify missing empty unsupported and mismatched files rejected."""
        self.assertEqual(self.mutate('/api/knowledge/sources/upload/', {}, format='multipart').status_code, 400)
        for upload in (SimpleUploadedFile('empty.pdf', b''), SimpleUploadedFile('lecture.exe', b'%PDF-1.7\n'),
                       SimpleUploadedFile('lecture.pdf', b'not a PDF'), SimpleUploadedFile('lecture.docx', b'not a ZIP')):
            self.assertEqual(self.upload(upload).status_code, 400)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])

    def test_actual_stream_limit_returns_413_without_file_or_source(self):
        """Verify actual stream limit returns 413 without file or source."""
        with override_settings(KNOWLEDGE_MAX_FILE_BYTES=32, FILE_UPLOAD_MAX_MEMORY_SIZE=1):
            response = self.upload(SimpleUploadedFile('large.pdf', b'%PDF-1.7\n' + b'x' * 40))
        self.assertEqual(response.status_code, 413)
        self.assertIn('200 MB', response.json()['detail'])
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(list(Path(settings.FILE_UPLOAD_TEMP_DIR).iterdir()), [])

    def test_multiple_files_same_or_different_field_rejected_without_storage(self):
        """Verify multiple files same or different field rejected without storage."""
        with override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1):
            for data in ({'file': [sample_file('one.pdf'), sample_file('two.pdf')]},
                         {'file': sample_file('one.pdf'), 'another': sample_file('two.pdf')}):
                response = self.mutate('/api/knowledge/sources/upload/', data, format='multipart')
                self.assertEqual(response.status_code, 400)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(list(Path(settings.FILE_UPLOAD_TEMP_DIR).iterdir()), [])

    def test_duplicate_file_rejected_and_website_registration_unchanged(self):
        """Binary identity is reserved; website duplicates remain outside that policy."""
        first = self.upload()
        second = self.upload()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()['code'], 'DUPLICATE_SOURCE')
        files = list(KnowledgeSource.objects.values_list('file', flat=True))
        self.assertEqual(len(set(files)), 1)
        for _ in range(2):
            self.assertEqual(self.mutate('/api/knowledge/sources/website/', {'source_url': 'https://example.com'}).status_code, 201)
        self.assertEqual(KnowledgeSource.objects.count(), 3)
        self.assertEqual(len(self.stored_files()), 1)

    def test_listing_detail_status_fields_pagination_and_no_paths(self):
        """Verify listing detail status fields pagination and no paths."""
        response = self.upload(sample_file(r'C:\private\Lecture.pdf'))
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertNotIn('Lecture', source.file.name)
        self.assertTrue(Path(source.file.path).resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()))
        expected = {'id', 'title', 'source_type', 'original_filename', 'source_url', 'status', 'current_stage',
                    'failed_stage', 'error_message', 'uploaded_at', 'processing_started_at', 'processing_completed_at',
                    'deletion_requested_at', 'delete_after', 'undo_available'}
        for result in (response, self.client.get(f'/api/knowledge/sources/{source.pk}/')):
            response_fields = expected if result is response else expected | {'distinct_user_count', 'conversation_count'}
            self.assertEqual(set(result.json()), response_fields)
            for secret in (str(settings.MEDIA_ROOT), source.file.path, source.file.name, 'uploaded_by', 'metadata'):
                self.assertNotIn(secret, result.content.decode())
        for _ in range(50):
            services.register_website(self.admin, 'https://example.com/scala')
        listed = self.client.get('/api/knowledge/sources/').json()
        self.assertEqual(listed['count'], 51)
        self.assertEqual(len(listed['results']), 50)
        self.assertEqual(listed['results'][0]['id'], str(source.pk))
        self.assertEqual(len(self.client.get('/api/knowledge/sources/?page=2').json()['results']), 1)
        self.assertEqual(self.client.get(f'/api/knowledge/sources/{uuid.uuid4()}/').status_code, 404)

    def test_uploaded_files_have_no_public_or_admin_serving_route(self):
        """Verify uploaded files have no public or admin serving route."""
        response = self.upload()
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        for client in (self.client, APIClient()):
            self.assertEqual(client.get(source.file.url).status_code, 404)
            self.assertEqual(client.get('/media/' + source.file.name).status_code, 404)

    def test_csrf_and_foreign_origin_denied_for_registration_and_upload(self):
        """Verify csrf and foreign origin denied for registration and upload."""
        self.assertEqual(self.client.post('/api/knowledge/sources/upload/', {'file': sample_file()}, format='multipart').status_code, 403)
        self.assertEqual(self.client.post('/api/knowledge/sources/website/', {'source_url': 'https://example.com'}, format='json').status_code, 403)
        response = self.mutate('/api/knowledge/sources/website/', {'source_url': 'https://example.com'}, HTTP_ORIGIN='https://foreign.example')
        self.assertEqual(response.status_code, 403)
        self.assertFalse(KnowledgeSource.objects.exists())

    def test_malformed_and_unsafe_url_api_inputs_never_create_sources(self):
        """Verify malformed and unsafe url api inputs never create sources."""
        for url in ('bad-url', 'ftp://example.com', 'http://localhost', 'http://127.0.0.1', 'https://10.0.0.1', 'https://user@example.com'):
            self.assertEqual(self.mutate('/api/knowledge/sources/website/', {'source_url': url}).status_code, 400)
        self.assertFalse(KnowledgeSource.objects.exists())

    def test_status_role_metadata_and_storage_fields_cannot_be_supplied(self):
        """Verify status role metadata and storage fields cannot be supplied."""
        for field, value in (('status', 'INDEXED'), ('source_type', 'PDF'), ('uploaded_by', self.student.pk),
                             ('current_stage', 'EXTRACTION'), ('metadata', '{}'), ('file_path', '../source.pdf'),
                             ('content_hash', 'a' * 64)):
            self.assertEqual(self.upload(**{field: value}).status_code, 400)
            response = self.mutate('/api/knowledge/sources/website/', {'source_url': 'https://example.com', field: value})
            self.assertEqual(response.status_code, 400)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])

    def test_optional_title_validation_and_no_user_supplied_mime_trust(self):
        """Verify optional title validation and no user supplied mime trust."""
        for title in ('', ' \n ', 'x' * 256):
            self.assertEqual(self.upload(title=title).status_code, 400)
        # Actual marker/extension drives type, not the client Content-Type claim.
        upload = sample_file()
        upload.content_type = 'text/html'
        response = self.upload(upload, title='  Course lecture  ')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['title'], 'Course lecture')
        self.assertEqual(response.json()['source_type'], 'PDF')

    def test_database_failure_cleans_saved_file_and_returns_safe_503(self):
        """Verify database failure cleans saved file and returns safe 503."""
        with patch.object(KnowledgeSource, 'save', side_effect=OperationalError('Database details and private path')):
            with self.assertLogs('knowledge.views', level='WARNING') as logs:
                response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('Database details', response.content.decode() + str(logs.output))
        self.assertEqual(self.stored_files(), [])
        self.assertFalse(KnowledgeSource.objects.exists())

    def test_storage_failure_cleans_partial_file_without_exposing_paths(self):
        """Verify storage failure cleans partial file without exposing paths."""
        storage = KnowledgeSource._meta.get_field('file').storage
        def broken_save(name, upload):
            """Inject a controlled callback for the storage failure cleans partial file
            without exposing paths scenario.
            """
            path = Path(storage.path(name))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'partial-file')
            raise OSError('Private filesystem error at ' + str(path))
        with patch.object(storage, 'save', side_effect=broken_save), self.assertLogs('knowledge.views', level='WARNING') as logs:
            response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('Private filesystem error', response.content.decode() + str(logs.output))
        self.assertEqual(self.stored_files(), [])
        self.assertFalse(KnowledgeSource.objects.exists())

    def test_service_role_recheck_blocks_stale_student_guest_and_disabled_users(self):
        """Verify service role recheck blocks stale student guest and disabled users."""
        for user in (self.student, AnonymousUser(), self.disabled):
            with self.assertRaises(services.SourceAccessDenied):
                services.register_file(user, sample_file())
            with self.assertRaises(services.SourceAccessDenied):
                services.register_website(user, 'https://example.com')
        get_user_model().objects.filter(pk=self.admin.pk).update(is_staff=False)
        with self.assertRaises(services.SourceAccessDenied):
            services.register_file(self.admin, sample_file())
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])

    def test_only_registration_and_read_methods_exist_and_responses_are_noncacheable(self):
        """Verify only registration and read methods exist and responses are noncacheable."""
        source = services.register_website(self.admin, 'https://example.com')
        for path in ('/api/knowledge/sources/', f'/api/knowledge/sources/{source.pk}/'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
            self.assertTrue(response['Content-Type'].startswith('application/json'))
            self.assertEqual(self.mutate(path, {}, method='delete').status_code, 405)
            self.assertEqual(self.mutate(path, {}, method='patch').status_code, 405)
        self.assertEqual(self.client.get('/api/knowledge/sources/upload/').status_code, 405)
        self.assertEqual(self.client.get('/api/knowledge/sources/website/').status_code, 405)
        self.assertEqual(self.mutate('/api/knowledge/sources/upload/', {}).status_code, 415)
        self.assertFalse(DocumentChunk.objects.exists())

    def test_denied_users_never_parse_upload_bodies(self):
        """Verify denied users never parse upload bodies."""
        for user in (self.student, self.disabled, None):
            client = APIClient(enforce_csrf_checks=True)
            if user is not None:
                client.force_login(user)
            with patch.object(SingleSourceUploadHandler, 'new_file', side_effect=AssertionError('No upload parsing permitted')):
                response = self.mutate('/api/knowledge/sources/upload/', {'file': sample_file()}, client=client, format='multipart')
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.stored_files(), [])

    def test_name_allocation_failure_does_not_delete_preexisting_storage(self):
        """Verify name allocation failure does not delete preexisting storage."""
        storage = KnowledgeSource._meta.get_field('file').storage
        existing = storage.save('knowledge_sources/existing.pdf', sample_file())
        with patch.object(storage, 'get_available_name', side_effect=OSError('Name allocation failed')):
            with patch.object(storage, 'delete', side_effect=AssertionError('Existing storage must be preserved')):
                with self.assertLogs('knowledge.views', level='WARNING'):
                    response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertTrue(storage.exists(existing))
        self.assertFalse(KnowledgeSource.objects.exists())
