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
from .test_embeddings import provider
from .test_extraction import docx_bytes, pdf_bytes, pptx_bytes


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

    def test_all_nine_stages_are_persisted_and_only_final_success_indexes(self):
        source = self.source()
        observed = []

        def progress(source_id, stage, status):
            """Inject a controlled callback for the all nine stages are persisted and only
            final success indexes scenario.
            """
            current = KnowledgeSource.objects.get(pk=source_id)
            self.assertEqual((current.status, current.current_stage), (status, stage))
            observed.append((stage, status))
            if status == 'PROCESSING':
                self.assertIsNotNone(current.ingestion_attempt_id)
                self.assertIsNone(current.processing_completed_at)

        result = IngestionWorker(provider=provider(), on_progress=progress).run()
        self.assertEqual(result, QueueResult(indexed=1))
        self.assertEqual(observed[:-1], [(stage, 'PROCESSING') for stage in KnowledgeSource.Stage.values])
        self.assertEqual(observed[-1], ('FINAL_VERIFICATION', 'INDEXED'))
        source.refresh_from_db()
        self.assertEqual(source.status, 'INDEXED')
        self.assertEqual(source.failed_stage, '')
        self.assertEqual(source.error_message, '')
        self.assertIsNone(source.ingestion_attempt_id)
        self.assertGreaterEqual(source.processing_completed_at, source.processing_started_at)
        chunks = list(source.chunks.all())
        self.assertEqual([chunk.chunk_index for chunk in chunks], [0, 1])
        self.assertEqual([chunk.page_number for chunk in chunks], [1, 2])
        self.assertEqual(chunks[0].text, 'Scala values')
        self.assertTrue(all(chunk.embedding is not None for chunk in chunks))

    def test_fifo_order_uses_upload_time_and_uuid_tiebreak(self):
        sources = [self.source(id=uuid.UUID(int=index)) for index in (3, 2, 1)]
        same = timezone.now() - timedelta(hours=1)
        KnowledgeSource.objects.filter(pk__in=[sources[0].pk, sources[1].pk]).update(uploaded_at=same)
        KnowledgeSource.objects.filter(pk=sources[2].pk).update(uploaded_at=same - timedelta(hours=1))
        started = []
        result = IngestionWorker(provider=provider(), on_progress=lambda pk, stage, status:
            started.append(pk) if stage == 'FILE_VALIDATION' else None).run()
        self.assertEqual(started, [sources[2].pk, sources[1].pk, sources[0].pk])
        self.assertEqual(result.indexed, 3)

    def test_multiple_supported_file_formats_complete_in_one_queue_run(self):
        sources = [self.source(kind) for kind in ('PDF', 'PPTX', 'DOCX')]
        result = IngestionWorker(provider=provider()).run()
        self.assertEqual((result.indexed, result.failed), (3, 0))
        for source in sources:
            source.refresh_from_db()
            self.assertEqual(source.status, 'INDEXED')
            self.assertTrue(source.chunks.exists())
        self.assertTrue(sources[1].chunks.exclude(slide_number=None).exists())

    def test_website_uses_existing_safe_extractor_and_preserves_locations(self):
        source = self.source('WEBSITE')
        with patch('knowledge.extraction.web.fetch_page', return_value=(
                b'<html><title>Scala notes</title><body><h1>Values</h1><p>Scala   values.</p></body></html>',
                SimpleNamespace(get_content_charset=lambda: 'utf-8', get_content_type=lambda: 'text/html'),
                source.source_url, 0)):
            result = IngestionWorker(provider=provider()).run()
        self.assertEqual(result.indexed, 1)
        chunk = source.chunks.first()
        self.assertEqual(chunk.metadata['extraction']['page_title'], 'Scala notes')
        self.assertEqual(chunk.metadata['source']['url'], source.source_url)
        self.assertIn('Scala values.', chunk.text)

    def test_corrupt_file_fails_extraction_and_next_source_completes(self):
        broken = self.source(data=b'%PDF-1.7\ninvalid PDF structure')
        good = self.source()
        result = IngestionWorker(provider=provider()).run()
        broken.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual((result.indexed, result.failed), (1, 1))
        self.assertEqual((broken.status, broken.failed_stage), ('FAILED', 'TEXT_EXTRACTION'))
        self.assertEqual(good.status, 'INDEXED')
        self.assertFalse(broken.chunks.exists())

    def test_file_format_and_size_fail_at_validation(self):
        source = self.source(data=b'<html>not PDF</html>')
        result = IngestionWorker(provider=provider()).run()
        source.refresh_from_db()
        self.assertEqual(result.failed, 1)
        self.assertEqual(source.failed_stage, 'FILE_VALIDATION')
        oversized = self.source()
        with override_settings(KNOWLEDGE_MAX_FILE_BYTES=1):
            IngestionWorker(provider=provider()).run()
        oversized.refresh_from_db()
        self.assertEqual(oversized.failed_stage, 'FILE_VALIDATION')
        self.assertIn('200 MB', oversized.error_message)

    def test_worker_revalidates_decimal_upload_limit_for_every_document_type(self):
        """Exercise the real pipeline with synthetic sizes, including the former MiB cap."""
        self.assertEqual(settings.KNOWLEDGE_MAX_FILE_BYTES, 200_000_000)
        file_class = ingestion.File
        for kind in ('PDF', 'PPTX', 'DOCX'):
            for size in (199_999_999, 200_000_000, 200_000_001, 209_715_200):
                with self.subTest(kind=kind, size=size):
                    source = self.source(kind)

                    def sized_file(stream, *, name):
                        # Override only size metadata; real tiny documents still
                        # pass through extraction, chunking and mocked embeddings.
                        wrapped = file_class(stream, name=name)
                        wrapped.size = size
                        return wrapped

                    with patch('knowledge.ingestion.File', side_effect=sized_file):
                        result = IngestionWorker(provider=provider()).run()
                    source.refresh_from_db()
                    if size <= 200_000_000:
                        self.assertEqual((result.indexed, result.failed), (1, 0))
                        self.assertEqual(source.status, 'INDEXED')
                        self.assertTrue(source.chunks.exists())
                    else:
                        self.assertEqual((result.indexed, result.failed), (0, 1))
                        self.assertEqual((source.status, source.failed_stage), ('FAILED', 'FILE_VALIDATION'))
                        self.assertIn('200 MB', source.error_message)
                        self.assertFalse(source.chunks.exists())

    def test_missing_stored_file_is_controlled_and_queue_continues(self):
        source = self.source()
        source.file.storage.delete(source.file.name)
        self.source()
        result = IngestionWorker(provider=provider()).run()
        source.refresh_from_db()
        self.assertEqual((result.failed, result.indexed), (1, 1))
        self.assertEqual(source.failed_stage, 'FILE_VALIDATION')
        self.assertNotIn(self.temp.name, source.error_message)

    def test_empty_document_and_unsafe_website_fail_without_embedding_calls(self):
        self.source(data=pdf_bytes(['']))
        unsafe = self.source('WEBSITE')
        KnowledgeSource.objects.filter(pk=unsafe.pk).update(source_url='http://127.0.0.1/')
        fake = provider()
        result = IngestionWorker(provider=fake).run()
        self.assertEqual(result.failed, 2)
        fake.embed_batch.assert_not_called()
        unsafe.refresh_from_db()
        self.assertEqual(unsafe.failed_stage, 'FILE_VALIDATION')

    def test_provider_failure_retains_partial_chunks_but_never_indexes_and_next_runs(self):
        first = self.source()
        second = self.source()
        fake = provider()
        fake.embed_batch.side_effect = [EmbeddingError('PROVIDER_FAILED'), [[0.25] * 1536] * 2]
        result = IngestionWorker(provider=fake).run()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((result.indexed, result.failed), (1, 1))
        self.assertEqual((first.status, first.failed_stage), ('FAILED', 'EMBEDDING_GENERATION'))
        self.assertTrue(all(chunk.embedding is None for chunk in first.chunks.all()))
        self.assertEqual(second.status, 'INDEXED')

    #Final — Chapter 5 §5.3: unusable vectors fail safely without stopping the queue
    def test_zero_vector_fails_and_next_source_still_indexes(self):
        """Legal pgvector zero values must fail ingestion rather than publish unusable evidence."""
        bad, good = self.source(), self.source()
        fake = provider()
        fake.embed_batch.side_effect = [[[0.0] * 1536] * 2, [[0.25] * 1536] * 2]
        result = IngestionWorker(provider=fake).run()
        bad.refresh_from_db()
        good.refresh_from_db()
        self.assertEqual((result.failed, result.indexed), (1, 1))
        self.assertEqual((bad.status, bad.failed_stage), ('FAILED', 'VECTOR_INDEXING'))
        self.assertEqual(bad.error_message, 'Stored vectors did not pass verification.')
        self.assertEqual(good.status, 'INDEXED')

    def test_one_zero_vector_among_valid_chunks_rejects_entire_source(self):
        """Every required searchable chunk must pass, not merely one chunk in the source."""
        source = self.source()
        fake = provider()
        fake.embed_batch.side_effect = lambda texts: [[0.25] * 1536, [0.0] * 1536]
        self.assertEqual(IngestionWorker(provider=fake).run().failed, 1)
        source.refresh_from_db()
        self.assertEqual((source.status, source.failed_stage), ('FAILED', 'VECTOR_INDEXING'))

    def test_final_verification_rejects_vector_changed_to_zero(self):
        """Repeat eligibility validation atomically before publishing INDEXED status."""
        source = self.source()

        def change_vector(source_id, stage, status):
            """Simulate a vector mutation between the first and final verification."""
            if source_id == source.pk and stage == 'FINAL_VERIFICATION' and status == 'PROCESSING':
                DocumentChunk.objects.filter(source=source).update(embedding=[0.0] * 1536)

        result = IngestionWorker(provider=provider(), on_progress=change_vector).run()
        source.refresh_from_db()
        self.assertEqual(result.failed, 1)
        self.assertEqual((source.status, source.failed_stage), ('FAILED', 'FINAL_VERIFICATION'))

    def test_wrong_dimension_provider_response_never_indexes(self):
        """Malformed provider dimensions are rejected before vector persistence."""
        source = self.source()
        fake = provider()
        fake.embed_batch.side_effect = lambda texts: [[0.25] * 1535 for _ in texts]
        self.assertEqual(IngestionWorker(provider=fake).run().failed, 1)
        source.refresh_from_db()
        self.assertEqual((source.status, source.failed_stage), ('FAILED', 'EMBEDDING_GENERATION'))
        self.assertFalse(source.chunks.exclude(embedding=None).exists())

    def test_missing_embedding_configuration_is_recorded_at_embedding_stage(self):
        source = self.source()
        with override_settings(OPENAI_API_KEY='', EMBEDDING_MODEL='text-embedding-3-small'):
            result = IngestionWorker().run()
        source.refresh_from_db()
        self.assertEqual(result.failed, 1)
        self.assertEqual(source.failed_stage, 'EMBEDDING_GENERATION')
        self.assertIn('Configure', source.error_message)

    def test_unexpected_stage_failures_are_safe_and_do_not_stop_next_source(self):
        operations = [('_validate_storage', 'FILE_STORAGE'), ('extract_source', 'TEXT_EXTRACTION'),
                      ('clean_extracted_content', 'CLEANING'), ('build_chunks', 'CHUNKING'),
                      ('_store_chunk_drafts', 'METADATA_ATTACHMENT'), ('_verify_vectors', 'VECTOR_INDEXING')]
        for operation, stage in operations:
            with self.subTest(stage=stage):
                bad, good = self.source(), self.source()
                original = getattr(ingestion, operation)
                calls = 0

                def fail_first(*args, **kwargs):
                    """Inject a controlled callback for the unexpected stage failures are
                    safe and do not stop next source scenario.
                    """
                    nonlocal calls
                    calls += 1
                    if calls == 1:
                        raise RuntimeError('private-api-key C:/private/file.pdf')
                    return original(*args, **kwargs)

                with patch(f'knowledge.ingestion.{operation}', side_effect=fail_first):
                    result = IngestionWorker(provider=provider()).run()
                bad.refresh_from_db()
                good.refresh_from_db()
                self.assertEqual((result.failed, result.indexed), (1, 1))
                self.assertEqual(bad.failed_stage, stage)
                self.assertNotIn('private', bad.error_message)
                self.assertEqual(good.status, 'INDEXED')

    def test_missing_vectors_fail_before_final_indexed_status(self):
        source = self.source()
        with patch('knowledge.ingestion.embed_source_chunks', return_value=()):
            result = IngestionWorker(provider=provider()).run()
        source.refresh_from_db()
        self.assertEqual(result.failed, 1)
        self.assertEqual(source.failed_stage, 'VECTOR_INDEXING')

    def test_final_verification_rejects_changed_text_metadata_or_missing_vectors(self):
        for field, values in (('text', {'text': 'Changed'}), ('metadata', {'metadata': {}}),
                              ('embedding', {'embedding': None, 'embedding_model': ''})):
            with self.subTest(field=field):
                source = self.source()

                def alter(source_id, stage, status):
                    """Inject a controlled callback for the final verification rejects
                    changed text metadata or missing vectors scenario.
                    """
                    if source_id == source.pk and stage == 'FINAL_VERIFICATION' and status == 'PROCESSING':
                        DocumentChunk.objects.filter(source=source).update(**values)

                result = IngestionWorker(provider=provider(), on_progress=alter).run()
                source.refresh_from_db()
                self.assertEqual(result.failed, 1)
                self.assertEqual(source.failed_stage, 'FINAL_VERIFICATION')
                self.assertEqual(source.status, 'FAILED')

    def test_recovery_marks_orphan_processing_failed_then_runs_queued_source(self):
        orphan = self.source(status='PROCESSING', current_stage='EMBEDDING_GENERATION',
                             ingestion_attempt_id=uuid.uuid4(), processing_started_at=timezone.now())
        DocumentChunk.objects.create(source=orphan, chunk_index=0, text='Partial evidence')
        queued = self.source()
        result = IngestionWorker(provider=provider()).run()
        orphan.refresh_from_db()
        queued.refresh_from_db()
        self.assertEqual((result.interrupted, result.indexed), (1, 1))
        self.assertEqual(orphan.status, 'FAILED')
        self.assertEqual(orphan.failed_stage, 'EMBEDDING_GENERATION')
        self.assertIsNone(orphan.ingestion_attempt_id)
        self.assertIn('interrupted', orphan.error_message)
        self.assertEqual(queued.status, 'INDEXED')

    def test_retry_restarts_extraction_and_replaces_partial_chunks(self):
        source = self.source()
        fake = provider()
        fake.embed_batch.side_effect = EmbeddingError('PROVIDER_FAILED')
        IngestionWorker(provider=fake).run()
        old_ids = list(source.chunks.values_list('id', flat=True))
        admin = get_user_model().objects.create_user('retry-admin@example.org', is_staff=True)
        services.retry_source(admin, source.pk)
        with patch('knowledge.ingestion.extract_source', wraps=ingestion.extract_source) as extract:
            result = IngestionWorker(provider=provider()).run()
        self.assertEqual(result.indexed, 1)
        extract.assert_called_once()
        self.assertTrue(set(old_ids).isdisjoint(source.chunks.values_list('id', flat=True)))
        self.assertEqual(source.chunks.count(), 2)

    def test_nonqueued_sources_are_skipped_and_empty_queue_is_safe(self):
        for state in ('INDEXED', 'FAILED', 'PENDING_DELETION'):
            self.source(status=state)
        fake = provider()
        self.assertEqual(IngestionWorker(provider=fake).run(), QueueResult())
        fake.embed_batch.assert_not_called()

    def test_nested_worker_cannot_claim_a_different_source(self):
        self.source()
        self.source()
        fake = provider()

        def nested(texts):
            """Inject a controlled callback for the nested worker cannot claim a different
            source scenario.
            """
            with self.assertRaises(QueueError) as caught:
                IngestionWorker(provider=provider()).run()
            self.assertEqual(caught.exception.code, 'BUSY')
            self.assertEqual(KnowledgeSource.objects.filter(status='PROCESSING').count(), 1)
            return [[0.25] * 1536 for text in texts]

        fake.embed_batch.side_effect = nested
        self.assertEqual(IngestionWorker(provider=fake).run().indexed, 2)

    def test_pending_deletion_during_processing_is_not_overwritten(self):
        source = self.source()

        def cancel(pk, stage, status):
            """Inject a controlled callback for the pending deletion during processing is
            not overwritten scenario.
            """
            if stage == 'TEXT_EXTRACTION':
                KnowledgeSource.objects.filter(pk=pk).update(status='PENDING_DELETION')

        fake = provider()
        result = IngestionWorker(provider=fake, on_progress=cancel).run()
        source.refresh_from_db()
        self.assertEqual(result.cancelled, 1)
        self.assertEqual(source.status, 'PENDING_DELETION')
        fake.embed_batch.assert_not_called()

    def test_stale_attempt_cannot_finish_or_overwrite_new_owner(self):
        source = self.source()
        replacement = uuid.uuid4()

        def change_owner(pk, stage, status):
            """Inject a controlled callback for the stale attempt cannot finish or
            overwrite new owner scenario.
            """
            if stage == 'FINAL_VERIFICATION':
                KnowledgeSource.objects.filter(pk=pk).update(ingestion_attempt_id=replacement)

        result = IngestionWorker(provider=provider(), on_progress=change_owner).run()
        source.refresh_from_db()
        self.assertEqual(result.cancelled, 1)
        self.assertEqual(source.status, 'PROCESSING')
        self.assertEqual(source.ingestion_attempt_id, replacement)

    def test_lost_lock_during_provider_call_aborts_without_storing_vectors(self):
        source = self.source()
        fake = provider()

        def lose_lock(texts):
            """Inject a controlled callback for the lost lock during provider call aborts
            without storing vectors scenario.
            """
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_unlock(%s, %s)', INGESTION_LOCK_KEYS)
            return [[0.25] * 1536 for text in texts]

        fake.embed_batch.side_effect = lose_lock
        with self.assertRaises(QueueError):
            IngestionWorker(provider=fake).run()
        source.refresh_from_db()
        self.assertEqual(source.status, 'PROCESSING')
        self.assertTrue(all(chunk.embedding is None for chunk in source.chunks.all()))
        self.assertEqual(IngestionWorker(provider=provider()).run().interrupted, 1)
        source.refresh_from_db()
        self.assertEqual(source.status, 'FAILED')

    def test_ctrl_c_marks_current_source_failed_releases_lock_and_leaves_queue(self):
        source, next_source = self.source(), self.source()
        fake = provider()
        fake.embed_batch.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            IngestionWorker(provider=fake).run()
        source.refresh_from_db()
        next_source.refresh_from_db()
        self.assertEqual(source.status, 'FAILED')
        self.assertEqual(source.failed_stage, 'EMBEDDING_GENERATION')
        self.assertEqual(next_source.status, 'QUEUED')
        self.assertEqual(IngestionWorker(provider=provider()).run().indexed, 1)

    def test_reporting_failure_does_not_change_processing_result(self):
        source = self.source()
        result = IngestionWorker(provider=provider(), on_progress=lambda *args:
            (_ for _ in ()).throw(RuntimeError('broken display'))).run()
        source.refresh_from_db()
        self.assertEqual(result.indexed, 1)
        self.assertEqual(source.status, 'INDEXED')

    def test_only_one_processing_source_is_enforced_by_postgresql(self):
        self.source(status='PROCESSING')
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.source(status='PROCESSING')

    def test_new_migration_renames_legacy_stage_values_in_both_directions(self):
        source = self.source(status='FAILED', current_stage='EMBEDDING', failed_stage='EXTRACTION')
        migration = import_module('knowledge.migrations.0004_ingestion_queue')
        editor = SimpleNamespace(connection=connection)
        migration.forward_stages(apps, editor)
        source.refresh_from_db()
        self.assertEqual((source.current_stage, source.failed_stage), ('EMBEDDING_GENERATION', 'TEXT_EXTRACTION'))
        migration.reverse_stages(apps, editor)
        source.refresh_from_db()
        self.assertEqual((source.current_stage, source.failed_stage), ('EMBEDDING', 'EXTRACTION'))


class IngestionLockTests(TestCase):
    def test_independent_database_sessions_contend_and_release_correctly(self):
        other = connection.copy(alias='ingestion-lock-test')
        self.addCleanup(other.close)
        with QueueLock() as first:
            first.ensure_owned()
            second = QueueLock()
            second.db = other
            with self.assertRaises(QueueError) as caught:
                with second:
                    self.fail('Second session acquired the singleton lock')
            self.assertEqual(caught.exception.code, 'BUSY')
        second = QueueLock()
        second.db = other
        with second:
            second.ensure_owned()

    def test_closing_owner_session_releases_lock_without_timeout_recovery(self):
        other = connection.copy(alias='ingestion-disconnect-test')
        self.addCleanup(other.close)
        owner = QueueLock()
        owner.db = other
        with owner:
            other.close()
            with self.assertRaises(QueueError) as caught:
                owner.ensure_owned()
            self.assertEqual(caught.exception.code, 'LOCK_LOST')
            with QueueLock() as successor:
                successor.ensure_owned()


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

    def test_admin_retry_requeues_only_selected_failed_source_without_processing(self):
        other = KnowledgeSource.objects.create(title='Other', source_type='WEBSITE',
                                              source_url='https://example.org', status='FAILED')
        self.client.force_login(self.admin)
        result = self.client.post(self.url, {}, format='json')
        self.assertEqual(result.status_code, 202)
        self.source.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.source.status, 'QUEUED')
        self.assertEqual((self.source.current_stage, self.source.failed_stage, self.source.error_message), ('', '', ''))
        self.assertIsNone(self.source.processing_started_at)
        self.assertIsNone(self.source.processing_completed_at)
        self.assertEqual(other.status, 'FAILED')
        self.assertNotIn('ingestion_attempt_id', result.data)
        self.assertNotIn('file', result.data)

    def test_student_guest_and_disabled_admin_cannot_retry(self):
        for user in (self.student, None):
            self.client = APIClient()
            if user is not None:
                self.client.force_login(user)
            self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 403)
        self.source.refresh_from_db()
        self.assertEqual(self.source.status, 'FAILED')

    def test_retry_requires_failed_state_and_cannot_repeat_on_queued_source(self):
        self.client.force_login(self.admin)
        for state in ('QUEUED', 'PROCESSING', 'INDEXED', 'PENDING_DELETION'):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(status=state)
            self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 409)
        KnowledgeSource.objects.filter(pk=self.source.pk).update(status='FAILED')
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 202)
        self.assertEqual(self.client.post(self.url, {}, format='json').status_code, 409)

    def test_retry_missing_source_method_and_unexpected_body(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url, {'status': 'INDEXED'}, format='json').status_code, 400)
        self.assertEqual(self.client.post(f'/api/knowledge/sources/{uuid.uuid4()}/retry/',
                                         {}, format='json').status_code, 404)

    def test_retry_session_requires_csrf_and_list_detail_show_stage_failure(self):
        real = APIClient(enforce_csrf_checks=True)
        real.force_login(self.admin)
        self.assertEqual(real.post(self.url, {}, format='json').status_code, 403)
        detail = real.get(f'/api/knowledge/sources/{self.source.pk}/')
        self.assertEqual(detail.data['failed_stage'], 'TEXT_EXTRACTION')
        listing = real.get('/api/knowledge/sources/')
        self.assertEqual(listing.data['results'][0]['status'], 'FAILED')
        token = real.get('/api/auth/csrf/').data['csrfToken']
        self.assertEqual(real.post(self.url, {}, format='json', HTTP_X_CSRFTOKEN=token).status_code, 202)


class IngestionCommandTests(SimpleTestCase):
    def test_command_dispatches_drain_and_watch_options_without_provider_calls(self):
        for watch in (False, True):
            output = io.StringIO()
            with patch('knowledge.management.commands.process_ingestion_queue.IngestionWorker') as worker:
                worker.return_value.run.return_value = QueueResult(indexed=2, failed=1)
                call_command('process_ingestion_queue', watch=watch, poll_seconds=3, stdout=output)
                worker.return_value.run.assert_called_once_with(watch=watch, poll_seconds=3)
            self.assertIn('2 indexed, 1 failed', output.getvalue())

    def test_busy_or_database_error_is_reported_as_safe_command_error(self):
        with patch('knowledge.management.commands.process_ingestion_queue.IngestionWorker') as worker:
            worker.return_value.run.side_effect = QueueError('BUSY')
            with self.assertRaises(CommandError) as caught:
                call_command('process_ingestion_queue', stdout=io.StringIO())
            self.assertIn('Another ingestion worker', str(caught.exception))

    def test_watch_polls_then_processes_new_upload_and_stops_cleanly(self):
        worker = IngestionWorker(provider=provider())
        mock_lock = SimpleNamespace(ensure_owned=lambda: None)
        source = KnowledgeSource(title='Future source')
        with patch('knowledge.ingestion.QueueLock') as lock, patch.object(worker, '_recover', return_value=0), \
                patch.object(worker, '_claim', side_effect=[None, source, None]), \
                patch.object(worker, '_pipeline', return_value='INDEXED') as process, \
                patch('knowledge.ingestion.time.sleep', side_effect=[None, KeyboardInterrupt()]) as sleep:
            lock.return_value.__enter__.return_value = mock_lock
            with self.assertRaises(KeyboardInterrupt):
                worker.run(watch=True, poll_seconds=2)
        process.assert_called_once_with(source)
        self.assertEqual(sleep.call_count, 2)

    def test_invalid_poll_interval_is_rejected(self):
        for interval in (0, -1, 61, float('nan'), float('inf'), '2'):
            with self.assertRaises(ValueError):
                IngestionWorker().run(poll_seconds=interval)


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

    #Final — Chapter 5 §5.3: stage commits are observable while competing ingestion is denied
    def test_stages_are_committed_visible_to_another_session_and_second_worker_is_denied(self):
        for index in range(2):
            source = KnowledgeSource.objects.create(title=f'Ingestion fixture {index}', source_type='WEBSITE',
                                                    source_url='https://example.org/scala')
            self.source_ids.append(source.pk)
        seen = []
        denied = []

        def competing_worker():
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            try:
                IngestionWorker(provider=provider()).run()
                return 'UNEXPECTED_SUCCESS'
            except QueueError as error:
                return error.code
            finally:
                connections['default'].close()

        def progress(pk, stage, status):
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            with self.observer.cursor() as cursor:
                cursor.execute('SELECT status, current_stage FROM knowledge_knowledgesource WHERE id = %s', [pk])
                seen.append((pk, cursor.fetchone(), status, stage))
            if not denied:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    denied.append(executor.submit(competing_worker).result(timeout=10))

        def extract(source):
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            return ExtractedContent(source_id=str(source.pk), source_type=source.source_type,
                title=source.title, original_filename='', source_url=source.source_url,
                segments=(ExtractedSegment('Scala values', locator='Page'),))

        with patch('knowledge.ingestion.extract_source', side_effect=extract), \
                patch('knowledge.embeddings.openai_provider.OpenAI', side_effect=AssertionError('No real calls')):
            result = IngestionWorker(provider=provider(), on_progress=progress).run()
        self.assertEqual((result.indexed, result.failed), (2, 0))
        self.assertEqual(denied, ['BUSY'])
        self.assertEqual(len(seen), 20)
        for pk, actual, status, stage in seen:
            self.assertEqual(actual, (status, stage))
        self.assertEqual(KnowledgeSource.objects.filter(pk__in=self.source_ids, status='INDEXED').count(), 2)
