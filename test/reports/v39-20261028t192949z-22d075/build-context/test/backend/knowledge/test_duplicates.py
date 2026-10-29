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
from .test_uploads import sample_file

PDF = b'%PDF-1.7\nBinary identity fixture\n%%EOF'


class BinaryHashTests(SimpleTestCase):
    """Hash bounded blocks and reset the upload position for downstream storage."""
    def test_hash_is_exact_bounded_and_rewinds(self):
        """Reject unbounded reads and compare the digest with the reference bytes."""
        data = PDF + b'x' * (HASH_READ_BYTES * 2 + 3)
        class BoundedStream(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= HASH_READ_BYTES:
                    raise AssertionError('Unbounded hash read')
                return super().read(size)
        stream = BoundedStream(data)
        stream.seek(8)
        self.assertEqual(stream_sha256(stream), hashlib.sha256(data).hexdigest())
        self.assertEqual(stream.tell(), 0)

    def test_read_failure_still_rewinds(self):
        """A broken input cannot leave a partially consumed stream for another layer."""
        stream = io.BytesIO(PDF)
        with patch.object(stream, 'read', side_effect=OSError('synthetic read failure')):
            with self.assertRaises(OSError):
                stream_sha256(stream)
        self.assertEqual(stream.tell(), 0)


class DuplicateApiTests(TransactionTestCase):
    """Public contract and all statuses share the trusted binary reservation."""
    def setUp(self):
        """Create administrator, private test storage and explicit no-provider guards."""
        parent = Path(__file__).resolve().parent.parent / 'media'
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

    def test_same_bytes_same_name_and_renamed_all_formats(self):
        """Each supported binary format rejects both same-name and renamed copies."""
        for extension in ('pdf', 'pptx', 'docx'):
            data = sample_file('original.' + extension).read()
            self.assertEqual(self.upload('original.' + extension, data).status_code, 201)
            count = KnowledgeSource.objects.count()
            self.assert_duplicate(self.upload('original.' + extension, data), count)
            self.assert_duplicate(self.upload('renamed.' + extension, data), count)

    def test_different_bytes_same_and_different_names_allowed(self):
        """Filename equality never prevents different binary content."""
        for name, data in (('same.pdf', PDF), ('same.pdf', PDF + b'new'), ('other.pdf', PDF + b'other')):
            self.assertEqual(self.upload(name, data).status_code, 201)
        self.assertEqual(KnowledgeSource.objects.count(), 3)
        self.assertEqual(KnowledgeSource.objects.values('content_hash').distinct().count(), 3)

    def test_every_surviving_status_reserves_the_hash(self):
        """Pending deletion and failure are reservations, not permission to reupload."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        for state in KnowledgeSource.Status.values:
            source.status = state; source.save(update_fields=['status'])
            self.assert_duplicate(self.upload('renamed.pdf'))

    def test_hard_deletion_releases_hash(self):
        """Normal expired cleanup releases identity only after the source/file disappear."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        deletion.request_deletion(self.admin, source.pk)
        requested = timezone.now() - timedelta(minutes=3)
        KnowledgeSource.objects.filter(pk=source.pk).update(deletion_requested_at=requested, delete_after=requested + deletion.UNDO_WINDOW)
        self.assertEqual(deletion.process_due_deletions().deleted, 1)
        self.assertEqual(self.upload().status_code, 201)

    def test_hash_is_private_and_client_cannot_supply_it(self):
        """A digest is calculated from bytes and excluded from all public source fields."""
        self.assertEqual(self.upload(content_hash='a' * 64).status_code, 400)
        response = self.upload()
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.content_hash, hashlib.sha256(PDF).hexdigest())
        self.assertNotIn('content_hash', response.json())
        self.assertNotIn('content_hash', self.client.get(f'/api/knowledge/sources/{source.pk}/').json())

    def test_failed_retry_keeps_identity(self):
        """Retry requeues the original source without clearing its hash reservation."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        source.status = 'FAILED'; source.save(update_fields=['status'])
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.client.post(f'/api/knowledge/sources/{source.pk}/retry/', {}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 202)
        source.refresh_from_db(); self.assertEqual(source.content_hash, hashlib.sha256(PDF).hexdigest())
        self.assert_duplicate(self.upload())

    def test_unique_violation_race_maps_only_expected_constraint(self):
        """An existence-check miss is still a controlled duplicate before file storage."""
        self.upload()
        storage = KnowledgeSource._meta.get_field('file').storage
        with patch('knowledge.services.binary_already_registered', return_value=False), patch.object(storage, 'save') as save:
            self.assert_duplicate(self.upload())
        save.assert_not_called()

    def test_unrelated_integrity_error_is_not_duplicate(self):
        """Only the named hash constraint becomes DUPLICATE_SOURCE."""
        error = IntegrityError('private database detail')
        error.__cause__ = Exception()
        error.__cause__.diag = SimpleNamespace(constraint_name='unrelated_constraint')
        with patch.object(KnowledgeSource, 'save', side_effect=error), self.assertLogs('knowledge.views', level='WARNING'):
            response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('DUPLICATE_SOURCE', response.content.decode())
        self.assertNotIn('private database', response.content.decode())
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertFalse(any(p.is_file() for p in Path(settings.MEDIA_ROOT).rglob('*')))

    def test_storage_failure_rolls_back_reserved_hash(self):
        """A failed storage attempt leaves no reservation that blocks a later retry."""
        storage = KnowledgeSource._meta.get_field('file').storage
        with patch.object(storage, 'save', side_effect=OSError('synthetic storage failure')), self.assertLogs('knowledge.views', level='WARNING'):
            self.assertEqual(self.upload().status_code, 503)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.upload().status_code, 201)

    def test_legacy_null_copy_still_blocks_when_canonical_is_gone(self):
        """Unhashed legacy bytes remain reserved without modifying that legacy row."""
        source = KnowledgeSource.objects.get(pk=self.upload().json()['id'])
        KnowledgeSource.objects.filter(pk=source.pk).update(content_hash=None)
        self.assert_duplicate(self.upload('another-name.pdf'))
        source.refresh_from_db(); self.assertIsNone(source.content_hash)

    def test_websites_remain_repeatable_with_null_hash(self):
        """URL duplicates are outside the file identity policy."""
        for _ in range(2):
            token = self.client.get('/api/auth/csrf/').json()['csrfToken']
            response = self.client.post('/api/knowledge/sources/website/', {'source_url': 'https://example.com/scala'}, format='json', HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 201)
        self.assertEqual(KnowledgeSource.objects.filter(content_hash__isnull=True).count(), 2)


class DuplicateConcurrencyTests(TransactionTestCase):
    """Different administrators race on the database reservation, not an account lock."""
    #Final — Chapter 5 §5.3: concurrent binary-duplicate reservation permits one upload
    def test_two_simultaneous_uploads_only_one_stored_and_queued(self):
        """Force both existence checks to miss; uniqueness admits exactly one upload."""
        parent = Path(__file__).resolve().parent.parent / 'media'; parent.mkdir(exist_ok=True)
        admins = [get_user_model().objects.create_superuser(f'race-{i}@example.com') for i in range(2)]
        barrier = Barrier(2)
        def miss(*args):
            barrier.wait(timeout=15)
            return False
        def submit(pk):
            try:
                client = APIClient(); client.force_login(get_user_model().objects.get(pk=pk))
                response = client.post('/api/knowledge/sources/upload/', {'file': SimpleUploadedFile('race.pdf', PDF)}, format='multipart')
                return response.status_code, response.json()
            finally:
                connections['default'].close()
        with TemporaryDirectory(prefix='duplicate-race-', dir=parent) as directory, override_settings(MEDIA_ROOT=directory):
            with patch('knowledge.services.binary_already_registered', side_effect=miss), ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(submit, [a.pk for a in admins]))
            self.assertEqual(sorted(r[0] for r in results), [201, 409])
            self.assertEqual(next(r[1]['code'] for r in results if r[0] == 409), 'DUPLICATE_SOURCE')
            self.assertEqual(KnowledgeSource.objects.count(), 1)
            self.assertEqual(KnowledgeSource.objects.get().status, 'QUEUED')
            self.assertEqual(DocumentChunk.objects.count(), 0)
            self.assertEqual(len([p for p in Path(directory).rglob('*') if p.is_file()]), 1)


class LegacyHashMigrationTests(TransactionTestCase):
    """Exercise the real migration graph against duplicate legacy files, never live data."""
    def test_staged_migration_preserves_duplicates_and_prefers_citation_relationship(self):
        """Backfill one oldest indexed copy unless a cited copy is safer to retain."""
        parent = Path(__file__).resolve().parent.parent / 'media'; parent.mkdir(exist_ok=True)
        with TemporaryDirectory(prefix='duplicate-migration-', dir=parent) as directory, override_settings(MEDIA_ROOT=directory):
            old = [('knowledge', '0004_ingestion_queue')]
            latest = [('knowledge', '0007_source_binary_hash_constraints')]
            executor = MigrationExecutor(connection); executor.migrate(old)
            try:
                historical = executor.loader.project_state(old + [('chat', '0002_citation_chunk')]).apps
                Source = historical.get_model('knowledge', 'KnowledgeSource')
                # Other apps remain at their current schema during this isolated
                # knowledge rollback; use their current models for fixture inserts.
                User = get_user_model()
                Conversation = apps.get_model('chat', 'Conversation')
                Message = apps.get_model('chat', 'Message')
                Citation = apps.get_model('chat', 'Citation')
                from django.core.files.base import ContentFile
                copies = []
                for i in range(4):
                    source = Source(title=f'legacy-{i}', source_type='PDF', status='INDEXED')
                    source.file.save(f'legacy-{i}.pdf', ContentFile(PDF), save=True)
                    copies.append(source)
                # A separate duplicate group tests the documented oldest rule.
                oldest = Source(title='oldest', source_type='PDF', status='INDEXED')
                oldest.file.save('oldest.pdf', ContentFile(PDF + b'other'), save=True)
                newer = Source(title='newer', source_type='PDF', status='FAILED')
                newer.file.save('newer.pdf', ContentFile(PDF + b'other'), save=True)
                unavailable = Source.objects.create(title='missing', source_type='PDF', file='knowledge_sources/missing.pdf')
                user = User.objects.create(email='migration@example.com', password='!')
                chat = Conversation.objects.create(owner=user, title_ciphertext=b'synthetic-encrypted-fixture')
                message = Message.objects.create(conversation=chat, sequence=0, role='ASSISTANT', tier='TIER_1', content_ciphertext=b'synthetic-encrypted-fixture')
                citation = Citation.objects.create(message=message, source_id=copies[1].pk, source_identifier_snapshot=copies[1].pk, source_title_snapshot='legacy-1', source_type_snapshot='PDF', position=1)
                executor = MigrationExecutor(connection); executor.migrate(latest)
                hashes = dict(KnowledgeSource.objects.values_list('pk', 'content_hash'))
                self.assertEqual(hashes[copies[1].pk], hashlib.sha256(PDF).hexdigest())
                for row in [copies[0], copies[2], copies[3], newer, unavailable]:
                    self.assertIsNone(hashes[row.pk])
                self.assertEqual(hashes[oldest.pk], hashlib.sha256(PDF + b'other').hexdigest())
                self.assertEqual(KnowledgeSource.objects.count(), 7)
                self.assertEqual(Citation.objects.get(pk=citation.pk).source_id, copies[1].pk)
                self.assertEqual(len([p for p in Path(directory).rglob('*') if p.is_file()]), 6)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    KnowledgeSource.objects.create(title='race', source_type='PDF', file='knowledge_sources/unused.pdf', content_hash=hashlib.sha256(PDF).hexdigest())
            finally:
                MigrationExecutor(connection).migrate(latest)
