"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
import uuid

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.files.base import ContentFile
from django.core.management import call_command, CommandError
from django.db import DatabaseError, connection, connections, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Conversation, Message
from chat.services import append_assistant_message, append_student_message, create_conversation
from qa.generation import GenerationError, generate_tier1
from qa.retrieval import RetrievalStatus, retrieve
from qa.routing import route_question
from qa.test_generation import generation_provider
from qa.test_retrieval import chunk, provider as query_provider, vector
from .deletion import (DeletionConflict, DeletionResult, UNDO_WINDOW,
                       process_due_deletions, request_deletion, undo_deletion)
from .embeddings import EmbeddingError, embed_source_chunks
from .extraction import ExtractedContent, ExtractedSegment
from .ingestion import IngestionWorker
from .models import DocumentChunk, KnowledgeSource
from .services import SourceAccessDenied
from .test_embeddings import provider as ingestion_provider


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
                   RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='', ROUTING_MIN_SIMILARITY=None)
class SourceDeletionTests(TestCase):
    """Regression scenarios for Source Deletion Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated SourceDeletionTests fixtures for repeatable regression checks."""
        parent = Path(settings.BASE_DIR) / 'media'
        parent.mkdir(exist_ok=True)
        self.directory = TemporaryDirectory(prefix='phase17-tests-', dir=parent)
        self.addCleanup(self.directory.cleanup)
        self.media = Path(self.directory.name)
        self.assertTrue(self.media.resolve().is_relative_to(parent.resolve()))
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.admin = get_user_model().objects.create_user(email='deletion-admin@example.com', is_staff=True)
        self.student = get_user_model().objects.create_user(email='deletion-student@example.com')
        self.client = APIClient()
        self.client.force_login(self.admin)
        self.now = timezone.now()
        for target in ('knowledge.embeddings.openai_provider.OpenAI', 'qa.generation.openai_provider.OpenAI',
                       'knowledge.extraction.web.fetch_page'):
            guard = patch(target, side_effect=AssertionError('No external calls permitted'))
            guard.start()
            self.addCleanup(guard.stop)

    def source(self, kind='PDF', **fields):
        """Create a source fixture with the selected lifecycle state for this scenario."""
        values = dict(title='Scala deletion fixture', source_type=kind, status='INDEXED', uploaded_by=self.admin)
        values.update(fields)
        source = KnowledgeSource(**values)
        if kind == 'WEBSITE':
            source.source_url = 'https://example.com/scala'
        else:
            source.original_filename = f'lecture.{kind.lower()}'
            source.file.save(f'{uuid.uuid4().hex}.{kind.lower()}', ContentFile(b'private source fixture'), save=False)
        source.save()
        return source

    def request(self, source, at=None):
        """Schedule deletion of the fixture source through the trusted service."""
        with patch('knowledge.deletion.timezone.now', return_value=at or self.now):
            return request_deletion(self.admin, source.pk)

    def cleanup(self, at=None, **kwargs):
        """Run an expired-source cleanup sweep against the isolated test database."""
        with patch('knowledge.deletion.timezone.now', return_value=at or self.now + UNDO_WINDOW):
            return process_due_deletions(**kwargs)

    def undo(self, source, at=None):
        """Exercise undo with controlled fixture state and test time."""
        with patch('knowledge.deletion.timezone.now', return_value=at or self.now + timedelta(seconds=119)):
            return undo_deletion(self.admin, source.pk)

    def url(self, source, action='delete'):
        """Return the fixture source action route used by the deletion API tests."""
        return f'/api/knowledge/sources/{source.pk}/{action}/'

    def test_delete_sets_exact_two_minute_deadline_and_keeps_rows_and_file(self):
        """Verify delete sets exact two minute deadline and keeps rows and file."""
        source = self.source()
        material = chunk(source)
        path = Path(source.file.path)
        result = self.request(source)
        self.assertEqual(result.status, 'PENDING_DELETION')
        self.assertEqual(result.status_before_deletion, 'INDEXED')
        self.assertEqual(result.deletion_requested_at, self.now)
        self.assertEqual(result.delete_after, self.now + timedelta(minutes=2))
        self.assertTrue(path.exists())
        self.assertTrue(DocumentChunk.objects.filter(pk=material.pk).exists())

    def test_repeated_delete_does_not_extend_window_or_replace_prior_status(self):
        """Verify repeated delete does not extend window or replace prior status."""
        source = self.request(self.source())
        repeated = self.request(source, self.now + timedelta(seconds=60))
        self.assertEqual(repeated.delete_after, source.delete_after)
        self.assertEqual(repeated.status_before_deletion, 'INDEXED')

    def test_undo_restores_indexed_without_reingestion_or_vector_changes(self):
        """Verify undo restores indexed without reingestion or vector changes."""
        source = self.source()
        material = chunk(source)
        prior_vector = list(material.embedding)
        self.request(source)
        restored = self.undo(source)
        material.refresh_from_db()
        self.assertEqual(restored.status, 'INDEXED')
        self.assertIsNone(restored.deletion_requested_at)
        self.assertIsNone(restored.delete_after)
        self.assertEqual(restored.status_before_deletion, '')
        self.assertEqual(list(material.embedding), prior_vector)
        self.assertEqual(IngestionWorker(provider=ingestion_provider()).run().indexed, 0)
        self.assertEqual(self.cleanup().deleted, 0)
        self.assertTrue(Path(source.file.path).exists())

    def test_undo_restores_queued_and_failed_state_with_failure_details(self):
        """Verify undo restores queued and failed state with failure details."""
        for status in ('QUEUED', 'FAILED'):
            with self.subTest(status=status):
                source = self.source(status=status, failed_stage='TEXT_EXTRACTION', error_message='Extraction failed.')
                self.request(source)
                restored = self.undo(source)
                self.assertEqual(restored.status, status)
                self.assertEqual(restored.error_message, 'Extraction failed.')

    def test_processing_undo_requeues_and_invalidates_attempt(self):
        """Verify processing undo requeues and invalidates attempt."""
        source = self.source(status='PROCESSING', ingestion_attempt_id=uuid.uuid4(),
                             current_stage='EMBEDDING_GENERATION', processing_started_at=self.now)
        requested = self.request(source)
        self.assertIsNone(requested.ingestion_attempt_id)
        restored = self.undo(source)
        self.assertEqual(restored.status, 'QUEUED')
        self.assertIsNone(restored.ingestion_attempt_id)
        self.assertIsNone(restored.processing_started_at)
        self.assertEqual(restored.current_stage, '')

    def test_undo_just_before_deadline_allowed_at_deadline_rejected(self):
        """Verify undo just before deadline allowed at deadline rejected."""
        source = self.request(self.source())
        self.undo(source, self.now + UNDO_WINDOW - timedelta(microseconds=1))
        source = self.request(source)
        for at in (self.now + UNDO_WINDOW, self.now + UNDO_WINDOW + timedelta(seconds=1)):
            with self.subTest(at=at), self.assertRaises(DeletionConflict) as caught:
                self.undo(source, at)
            self.assertEqual(caught.exception.code, 'UNDO_EXPIRED')
        source.refresh_from_db()
        self.assertEqual(source.status, 'PENDING_DELETION')

    def test_undo_non_pending_and_repeated_undo_rejected(self):
        """Verify undo non pending and repeated undo rejected."""
        source = self.source()
        with self.assertRaises(DeletionConflict):
            self.undo(source)
        self.request(source)
        self.undo(source)
        with self.assertRaises(DeletionConflict):
            self.undo(source)

    def test_legacy_invalid_pending_metadata_cannot_delete_or_undo(self):
        """Verify legacy invalid pending metadata cannot delete or undo."""
        source = self.source(status='PENDING_DELETION', delete_after=self.now)
        self.assertEqual(self.cleanup().failed, 1)
        with self.assertRaises(DeletionConflict):
            self.undo(source)
        with self.assertRaises(DeletionConflict):
            self.request(source)
        self.assertTrue(Path(source.file.path).exists())

    def test_cleanup_before_deadline_preserves_everything(self):
        """Verify cleanup before deadline preserves everything."""
        source = self.request(self.source())
        self.assertEqual(self.cleanup(self.now + UNDO_WINDOW - timedelta(microseconds=1)), DeletionResult())
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())
        self.assertTrue(Path(source.file.path).exists())

    def test_hard_delete_all_uploaded_types_removes_files_chunks_and_vectors(self):
        """Verify hard delete all uploaded types removes files chunks and vectors."""
        for kind in ('PDF', 'PPTX', 'DOCX'):
            with self.subTest(kind=kind):
                source = self.source(kind)
                material = chunk(source)
                path = Path(source.file.path)
                self.request(source)
                self.assertEqual(self.cleanup().deleted, 1)
                self.assertFalse(KnowledgeSource.objects.filter(pk=source.pk).exists())
                self.assertFalse(DocumentChunk.objects.filter(pk=material.pk).exists())
                self.assertFalse(path.exists())

    def test_website_hard_delete_does_not_fetch_or_touch_storage(self):
        """Verify website hard delete does not fetch or touch storage."""
        source = self.request(self.source('WEBSITE'))
        with patch.object(KnowledgeSource._meta.get_field('file').storage, 'delete') as delete:
            self.assertEqual(self.cleanup().deleted, 1)
        delete.assert_not_called()

    def test_repeated_cleanup_is_idempotent_and_missing_file_is_allowed(self):
        """Verify repeated cleanup is idempotent and missing file is allowed."""
        source = self.request(self.source())
        source.file.storage.delete(source.file.name)
        self.assertEqual(self.cleanup().deleted, 1)
        self.assertEqual(self.cleanup(), DeletionResult())

    def test_active_sources_are_not_cleaned_even_with_past_timestamps(self):
        """Verify active sources are not cleaned even with past timestamps."""
        for status in ('QUEUED', 'PROCESSING', 'INDEXED', 'FAILED'):
            self.source(status=status, deletion_requested_at=self.now - UNDO_WINDOW,
                        delete_after=self.now - timedelta(seconds=1))
        self.assertEqual(self.cleanup(), DeletionResult())
        self.assertEqual(KnowledgeSource.objects.count(), 4)

    def test_storage_failure_rolls_back_rows_citation_links_and_retries(self):
        """Verify storage failure rolls back rows citation links and retries."""
        source = self.source()
        material = chunk(source)
        citation, message = self.citation(source, material)
        self.request(source)
        with patch.object(source.file.storage, 'delete', side_effect=OSError('secret filesystem path')):
            result = self.cleanup()
        self.assertEqual(result.failed, 1)
        source.refresh_from_db()
        citation.refresh_from_db()
        self.assertEqual(source.status, 'PENDING_DELETION')
        self.assertEqual((citation.source_id, citation.chunk_id), (source.pk, material.pk))
        self.assertTrue(Path(source.file.path).exists())
        self.assertEqual(self.cleanup().deleted, 1)
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())

    def test_database_delete_failure_does_not_touch_file(self):
        """Verify database delete failure does not touch file."""
        source = self.request(self.source())
        with patch('knowledge.deletion.KnowledgeSource.delete', side_effect=DatabaseError('private details')):
            self.assertEqual(self.cleanup().failed, 1)
        self.assertTrue(Path(source.file.path).exists())
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())

    def test_file_deleted_then_failure_keeps_expired_retry_state(self):
        """Verify file deleted then failure keeps expired retry state."""
        source = self.request(self.source())
        original = source.file.storage.delete
        def delete_then_fail(name):
            """Inject a controlled callback for the file deleted then failure keeps expired
            retry state scenario.
            """
            original(name)
            raise OSError('Commit-like interruption after storage deletion')
        with patch.object(source.file.storage, 'delete', side_effect=delete_then_fail):
            self.assertEqual(self.cleanup().failed, 1)
        self.assertFalse(Path(source.file.path).exists())
        source.refresh_from_db()
        self.assertEqual(source.status, 'PENDING_DELETION')
        with self.assertRaises(DeletionConflict):
            self.undo(source, self.now + UNDO_WINDOW)
        self.assertEqual(self.cleanup().deleted, 1)

    def test_failed_first_page_does_not_starve_later_due_sources(self):
        """Verify failed first page does not starve later due sources."""
        broken, valid = self.request(self.source()), self.request(self.source())
        original = broken.file.storage.delete
        def delete(name):
            """Inject a controlled callback for the failed first page does not starve later
            due sources scenario.
            """
            if name == broken.file.name:
                raise OSError('Cannot delete first file')
            original(name)
        with patch.object(broken.file.storage, 'delete', side_effect=delete):
            result = self.cleanup(limit=1)
        self.assertEqual((result.deleted, result.failed), (1, 1))
        self.assertTrue(KnowledgeSource.objects.filter(pk=broken.pk).exists())
        self.assertFalse(KnowledgeSource.objects.filter(pk=valid.pk).exists())

    def test_shared_storage_reference_is_not_deleted(self):
        """Verify shared storage reference is not deleted."""
        source = self.source()
        other = self.source()
        KnowledgeSource.objects.filter(pk=other.pk).update(file=source.file.name)
        self.request(source)
        self.assertEqual(self.cleanup().failed, 1)
        self.assertTrue(Path(source.file.path).exists())
        self.assertTrue(KnowledgeSource.objects.filter(pk=other.pk).exists())

    def test_unsafe_storage_names_and_paths_are_rejected_before_delete(self):
        """Verify unsafe storage names and paths are rejected before delete."""
        source = self.request(self.source())
        actual = source.file.name
        for name in ('../outside.pdf', 'other/outside.pdf', 'knowledge_sources/../outside.pdf',
                     'C:\\private\\outside.pdf'):
            KnowledgeSource.objects.filter(pk=source.pk).update(file=name)
            with patch.object(source.file.storage, 'delete') as delete:
                self.assertEqual(self.cleanup().failed, 1)
                delete.assert_not_called()
        KnowledgeSource.objects.filter(pk=source.pk).update(file=actual)
        with patch.object(source.file.storage, 'path', return_value=str(self.media / 'outside.pdf')), \
                patch.object(source.file.storage, 'delete') as delete:
            self.assertEqual(self.cleanup().failed, 1)
            delete.assert_not_called()

    def citation(self, source, material):
        """Build a historical citation fixture whose snapshots can be checked after
        deletion.
        """
        conversation = create_conversation(self.student)
        append_student_message(self.student, conversation.pk, 'Explain matching.')
        message = append_assistant_message(self.student, conversation.pk, 'A historical answer [S1]', tier='TIER_1')
        citation = Citation.objects.create(message=message, source=source, chunk=material, position=1,
            source_identifier_snapshot=source.pk, source_title_snapshot=source.title,
            source_type_snapshot=source.source_type, original_filename_snapshot=source.original_filename,
            source_url_snapshot=source.source_url, page_number_snapshot=3, slide_number_snapshot=2,
            locator_snapshot='Page 3 / section Pattern Matching')
        return citation, message

    def test_history_and_all_snapshots_survive_and_api_reports_unavailable(self):
        """Verify history and all snapshots survive and api reports unavailable."""
        source = self.source()
        material = chunk(source)
        citation, message = self.citation(source, material)
        snapshots = {f.name: getattr(citation, f.name) for f in Citation._meta.fields if f.name.endswith('_snapshot')}
        ciphertext = bytes(message.content_ciphertext)
        conversation_id = message.conversation_id
        self.request(source)
        self.cleanup()
        citation.refresh_from_db()
        message.refresh_from_db()
        self.assertIsNone(citation.source_id)
        self.assertIsNone(citation.chunk_id)
        for name, value in snapshots.items():
            self.assertEqual(getattr(citation, name), value)
        self.assertEqual(bytes(message.content_ciphertext), ciphertext)
        self.assertTrue(Conversation.objects.filter(pk=conversation_id).exists())
        self.assertEqual(Message.objects.filter(conversation_id=conversation_id).count(), 2)
        self.client.force_login(self.student)
        response = self.client.get(f'/api/chat/conversations/{conversation_id}/messages/')
        self.assertEqual(response.status_code, 200)
        historical = response.data['results'][1]
        self.assertEqual(historical['content'], message_content(message))
        self.assertFalse(historical['citations'][0]['source_available'])
        self.assertEqual(historical['citations'][0]['source_availability_message'], 'Source no longer available')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f'/api/chat/conversations/{conversation_id}/messages/').status_code, 403)

    def test_pending_deletion_immediately_excluded_and_undo_restores_retrieval(self):
        """Verify pending deletion immediately excluded and undo restores retrieval."""
        source = self.source()
        material = chunk(source)
        self.assertEqual(retrieve('Pattern matching?', provider=query_provider()).results[0].chunk_id, material.pk)
        self.request(source)
        self.assertEqual(retrieve('Pattern matching?', provider=query_provider()).status, RetrievalStatus.NO_INDEXED_SOURCES)
        self.undo(source)
        self.assertEqual(retrieve('Pattern matching?', provider=query_provider()).results[0].chunk_id, material.pk)

    def test_other_indexed_sources_remain_retrievable(self):
        """Verify other indexed sources remain retrievable."""
        removing, keeping = self.source(), self.source()
        chunk(removing)
        retained = chunk(keeping)
        self.request(removing)
        self.assertEqual([c.chunk_id for c in retrieve('Pattern matching?', provider=query_provider()).results], [retained.pk])

    def test_deletion_during_query_embedding_excludes_source(self):
        """Verify deletion during query embedding excludes source."""
        source = self.source()
        chunk(source)
        fake = query_provider()
        def embedding(texts):
            """Inject a controlled callback for the deletion during query embedding
            excludes source scenario.
            """
            self.request(source)
            return [vector() for _ in texts]
        fake.embed_batch.side_effect = embedding
        # Retrieval started with an indexed source; its fresh search finds none
        # after deletion. Preserve the existing Phase 12 NO_RESULTS outcome.
        result = retrieve('Pattern matching?', provider=fake)
        self.assertEqual(result.status, RetrievalStatus.NO_RESULTS)
        self.assertEqual(result.results, ())

    def test_deletion_during_tier1_generation_rejects_stale_citations(self):
        """Verify deletion during tier1 generation rejects stale citations."""
        source = self.source()
        chunk(source)
        decision = route_question('Pattern matching?', provider=query_provider())
        conversation = create_conversation(self.student)
        append_student_message(self.student, conversation.pk, 'Pattern matching?')
        grounded = generation_provider()
        initial = grounded.generate.return_value
        def generate(prompt):
            """Inject a controlled callback for the deletion during tier1 generation
            rejects stale citations scenario.
            """
            self.request(source)
            return initial
        grounded.generate.side_effect = generate
        with self.assertRaises(GenerationError) as caught:
            generate_tier1('Pattern matching?', decision, provider=grounded,
                           user=self.student, conversation_id=conversation.pk)
        self.assertEqual(caught.exception.code, 'STALE_EVIDENCE')
        self.assertEqual(conversation.messages.count(), 1)
        self.assertFalse(Citation.objects.exists())

    def test_queued_pending_source_is_not_claimed_by_ingestion(self):
        """Verify queued pending source is not claimed by ingestion."""
        source = self.request(self.source('WEBSITE', status='QUEUED'))
        self.assertEqual(IngestionWorker(provider=ingestion_provider()).run().indexed, 0)
        source.refresh_from_db()
        self.assertEqual(source.status, 'PENDING_DELETION')

    def test_delete_and_undo_during_embedding_rejects_old_attempt_vectors(self):
        """Verify delete and undo during embedding rejects old attempt vectors."""
        source = self.source('WEBSITE', status='PROCESSING', ingestion_attempt_id=uuid.uuid4())
        material = chunk(source, values=vector(0, 1))
        fake = ingestion_provider()
        def generate(texts):
            """Inject a controlled callback for the delete and undo during embedding
            rejects old attempt vectors scenario.
            """
            self.request(source)
            self.undo(source)
            return [vector() for _ in texts]
        fake.embed_batch.side_effect = generate
        with self.assertRaises(EmbeddingError) as caught:
            embed_source_chunks(source, provider=fake)
        self.assertEqual(caught.exception.code, 'STALE_CHUNKS')
        material.refresh_from_db()
        self.assertEqual(list(material.embedding), vector(0, 1))

    def test_processing_delete_cancels_old_worker_and_queue_continues(self):
        """Verify processing delete cancels old worker and queue continues."""
        source = self.source('WEBSITE', status='QUEUED')
        next_source = self.source('WEBSITE', status='QUEUED')
        def extract(row):
            """Inject a controlled callback for the processing delete cancels old worker
            and queue continues scenario.
            """
            return ExtractedContent(str(row.pk), row.source_type, row.title, '', row.source_url,
                                    (ExtractedSegment('Scala values', locator='Page'),))
        def cancel(pk, stage, status):
            """Inject a controlled callback for the processing delete cancels old worker
            and queue continues scenario.
            """
            if pk == source.pk and stage == 'TEXT_EXTRACTION':
                self.request(source)
        with patch('knowledge.ingestion.extract_source', side_effect=extract):
            result = IngestionWorker(provider=ingestion_provider(), on_progress=cancel).run()
        source.refresh_from_db()
        next_source.refresh_from_db()
        self.assertEqual((result.cancelled, result.indexed), (1, 1))
        self.assertEqual(source.status, 'PENDING_DELETION')
        self.assertEqual(next_source.status, 'INDEXED')

    def test_admin_endpoints_and_safe_countdown_fields(self):
        """Verify admin endpoints and safe countdown fields."""
        source = self.source()
        with patch('knowledge.deletion.timezone.now', return_value=self.now):
            response = self.client.post(self.url(source), {}, format='json')
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data['status'], 'PENDING_DELETION')
        self.assertTrue(response.data['undo_available'])
        self.assertIn('deletion_requested_at', response.data)
        self.assertIn('delete_after', response.data)
        for secret in (str(settings.MEDIA_ROOT), source.file.path, source.file.name):
            self.assertNotIn(secret, response.content.decode())
        detail = self.client.get(f'/api/knowledge/sources/{source.pk}/')
        listing = self.client.get('/api/knowledge/sources/')
        self.assertTrue(detail.data['undo_available'])
        self.assertTrue(listing.data['results'][0]['undo_available'])
        self.assertEqual(self.client.post(self.url(source, 'undo-delete'), {}, format='json').status_code, 200)

    def test_guest_student_and_inactive_admin_denied_for_both_actions(self):
        """Verify guest student and inactive admin denied for both actions."""
        source = self.source()
        for user in (None, self.student):
            self.client.logout()
            if user:
                self.client.force_login(user)
            for action in ('delete', 'undo-delete'):
                self.assertEqual(self.client.post(self.url(source, action), {}, format='json').status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url(source), {}, format='json').status_code, 403)
        with self.assertRaises(SourceAccessDenied):
            request_deletion(self.admin, source.pk)
        with self.assertRaises(SourceAccessDenied):
            undo_deletion(AnonymousUser(), source.pk)

    def test_missing_source_wrong_methods_and_nonempty_body_rejected(self):
        """Verify missing source wrong methods and nonempty body rejected."""
        source = self.source()
        for action in ('delete', 'undo-delete'):
            self.assertEqual(self.client.get(self.url(source, action)).status_code, 405)
            self.assertEqual(self.client.delete(self.url(source, action)).status_code, 405)
            self.assertEqual(self.client.post(f'/api/knowledge/sources/{uuid.uuid4()}/{action}/', {}, format='json').status_code, 404)
            for body in ({'delete_after': 'now'}, [], 'override'):
                self.assertEqual(self.client.post(self.url(source, action), body, format='json').status_code, 400)

    def test_expired_undo_api_returns_conflict_even_before_cleanup(self):
        """Verify expired undo api returns conflict even before cleanup."""
        source = self.request(self.source(), self.now - UNDO_WINDOW)
        response = self.client.post(self.url(source, 'undo-delete'), {}, format='json')
        self.assertEqual(response.status_code, 409)
        self.assertIn('expired', response.data['detail'])
        self.assertFalse(self.client.get(f'/api/knowledge/sources/{source.pk}/').data['undo_available'])

    def test_actions_use_session_csrf_and_never_cache(self):
        """Verify actions use session csrf and never cache."""
        source = self.source()
        real = APIClient(enforce_csrf_checks=True)
        real.force_login(self.admin)
        self.assertEqual(real.post(self.url(source), {}, format='json').status_code, 403)
        token = real.get('/api/auth/csrf/').data['csrfToken']
        response = real.post(self.url(source), {}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 202)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(real.post(self.url(source, 'undo-delete'), {}, format='json').status_code, 403)
        self.assertEqual(real.post(self.url(source, 'undo-delete'), {}, format='json', HTTP_X_CSRFTOKEN=token).status_code, 200)

    def test_delete_api_masks_database_errors(self):
        """Verify delete api masks database errors."""
        source = self.source()
        with patch('knowledge.views.deletion.request_deletion', side_effect=DatabaseError('private password/path')):
            response = self.client.post(self.url(source), {}, format='json')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private', response.content.decode())


class DeletionCommandTests(SimpleTestCase):
    """Regression scenarios for Deletion Command Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Mock the account sweep too: these command tests must remain database-free."""
        self.account_cleanup = patch(
            'knowledge.management.commands.process_pending_deletions.process_pending_account_deletions',
            return_value=(0, 0),
        ).start()
        self.addCleanup(patch.stopall)

    def test_single_pass_dispatch_and_summary(self):
        """Verify single pass dispatch and summary."""
        output = io.StringIO()
        with patch('knowledge.management.commands.process_pending_deletions.process_due_deletions',
                   return_value=DeletionResult(deleted=2)) as cleanup:
            call_command('process_pending_deletions', stdout=output)
        cleanup.assert_called_once_with()
        self.account_cleanup.assert_called_once_with()
        self.assertIn('2 deleted', output.getvalue())

    def test_watch_polls_and_stops_cleanly(self):
        """Verify watch polls and stops cleanly."""
        output = io.StringIO()
        with patch('knowledge.management.commands.process_pending_deletions.process_due_deletions',
                   side_effect=[DeletionResult(), DeletionResult(deleted=1)]) as cleanup, \
                patch('knowledge.management.commands.process_pending_deletions.time.sleep',
                      side_effect=[None, KeyboardInterrupt()]) as sleep:
            call_command('process_pending_deletions', watch=True, poll_seconds=0.5, stdout=output)
        self.assertEqual(cleanup.call_count, 2)
        self.assertEqual(sleep.call_count, 2)
        self.assertIn('Pending deletions remain', output.getvalue())

    def test_failure_summary_and_database_errors_are_safe(self):
        """Verify failure summary and database errors are safe."""
        for result in (DeletionResult(failed=1), DatabaseError('raw secret')):
            with patch('knowledge.management.commands.process_pending_deletions.process_due_deletions') as cleanup:
                if isinstance(result, Exception):
                    cleanup.side_effect = result
                else:
                    cleanup.return_value = result
                with self.assertRaises(CommandError) as caught:
                    call_command('process_pending_deletions', stdout=io.StringIO())
                self.assertNotIn('raw secret', str(caught.exception))

    def test_invalid_polling_interval_and_batch_size_rejected(self):
        """Verify invalid polling interval and batch size rejected."""
        for interval in (0, 61, float('nan'), float('inf'), '2', True):
            with self.assertRaises(CommandError):
                call_command('process_pending_deletions', poll_seconds=interval, stdout=io.StringIO())
        for limit in (0, 1001, '100', True):
            with self.assertRaises(ValueError):
                process_due_deletions(limit=limit)

    def test_command_cannot_run_inside_outer_transaction(self):
        """Verify command cannot run inside outer transaction."""
        with patch('knowledge.management.commands.process_pending_deletions.connection') as db:
            db.in_atomic_block = True
            with self.assertRaises(CommandError):
                call_command('process_pending_deletions', stdout=io.StringIO())


class DeletionConcurrencyTests(unittest.TestCase):
    """Autocommit/independent sessions; remove only these UUID-tagged fixtures."""
    def setUp(self):
        """Prepare isolated DeletionConcurrencyTests fixtures for repeatable regression
        checks.
        """
        self.assertFalse(connection.in_atomic_block)
        self.ids = []
        self.addCleanup(lambda: KnowledgeSource.objects.filter(pk__in=self.ids).delete())

    def source(self):
        """Create a source fixture with the selected lifecycle state for this scenario."""
        now = timezone.now()
        source = KnowledgeSource.objects.create(title='Phase 17 concurrency fixture', source_type='WEBSITE',
            source_url='https://example.com/scala', status='PENDING_DELETION', status_before_deletion='INDEXED',
            deletion_requested_at=now - UNDO_WINDOW, delete_after=now)
        self.ids.append(source.pk)
        return source

    def test_locked_source_skipped_then_deleted_after_lock_release(self):
        """Verify locked source skipped then deleted after lock release."""
        source = self.source()
        observer = connection.copy(alias='deletion-observer')
        self.addCleanup(observer.close)
        observer.set_autocommit(False)
        try:
            with observer.cursor() as cursor:
                cursor.execute('SELECT id FROM knowledge_knowledgesource WHERE id = %s FOR UPDATE', [source.pk])
            self.assertEqual(process_due_deletions(), DeletionResult(skipped=1))
        finally:
            observer.rollback()
            observer.set_autocommit(True)
        self.assertEqual(process_due_deletions(), DeletionResult(deleted=1))

    def test_two_workers_delete_source_once(self):
        """Verify two workers delete source once."""
        source = self.source()
        barrier = Barrier(2)
        def cleanup():
            """Inject a controlled callback for the two workers delete source once
            scenario.
            """
            try:
                barrier.wait(timeout=10)
                return process_due_deletions()
            finally:
                connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(cleanup) for _ in range(2)]
            results = [job.result(timeout=15) for job in jobs]
        self.assertEqual(sum(r.deleted for r in results), 1)
        self.assertEqual(sum(r.failed for r in results), 0)
        self.assertFalse(KnowledgeSource.objects.filter(pk=source.pk).exists())

    def test_durable_cleanup_refuses_outer_transaction_without_deleting(self):
        """Verify durable cleanup refuses outer transaction without deleting."""
        source = self.source()
        with transaction.atomic():
            self.assertEqual(process_due_deletions(), DeletionResult(failed=1))
            self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())
        self.assertEqual(process_due_deletions(), DeletionResult(deleted=1))
