"""Persistent FIFO source processing across short transactions; only final verification
promotes INDEXED.

Belongs to knowledge.
"""
from dataclasses import dataclass
import time
import uuid

from django.core.files.base import File
from django.db import DatabaseError, models, transaction
from django.utils import timezone

from .chunk_storage import _store_chunk_drafts
from .chunking import ChunkingError, build_chunks, clean_extracted_content
from .embedding_config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL_ID
from .embeddings import EmbeddingError, embed_source_chunks
from .embeddings.openai_provider import OpenAIEmbeddingProvider
from .extraction import ExtractionError, extract_source
from .ingestion_config import INGESTION_POLL_SECONDS
from .ingestion_lock import QueueError, QueueLock
from .models import DocumentChunk, KnowledgeSource
from .validation import InvalidSourceInput, safe_filename, validate_upload, validate_website_url

_STAGE_ERRORS = {
    'FILE_VALIDATION': 'The registered file or website address failed validation.',
    'FILE_STORAGE': 'The registered source file is missing or cannot be read.',
    'TEXT_EXTRACTION': 'The source text could not be extracted.',
    'CLEANING': 'The extracted text could not be cleaned.',
    'CHUNKING': 'The cleaned content could not be chunked.',
    'METADATA_ATTACHMENT': 'The source chunks and location metadata could not be stored.',
    'EMBEDDING_GENERATION': 'Embedding generation could not be completed.',
    'VECTOR_INDEXING': 'Stored vectors did not pass verification.',
    'FINAL_VERIFICATION': 'The complete source did not pass final verification.',
}
INTERRUPTED_MESSAGE = 'Source processing was interrupted. Retry this source to restart ingestion.'


class IngestionFailure(Exception):
    """Source state, stored content or vectors failed an ingestion-stage check."""
    pass


class AttemptCancelled(Exception):
    """The source is gone or no longer belongs to this processing attempt."""


@dataclass(frozen=True)
class QueueResult:
    """Counts from one worker drain, including abandoned/cancelled attempts.

    These counters report outcomes; persistent source rows remain the queue authority.
    """
    indexed: int = 0
    failed: int = 0
    interrupted: int = 0
    cancelled: int = 0


def _identity(source):
    """Snapshot source input identity so a changed file/URL/title cannot be silently
    processed as the old registration.
    """
    return (source.title, source.source_type, source.original_filename, source.file.name, source.source_url)


def _fingerprint(chunk):
    """Snapshot chunk identity, text and location metadata for final unchanged-content
    verification.
    """
    return (chunk.pk, chunk.chunk_index, chunk.text, chunk.page_number,
            chunk.slide_number, chunk.locator, chunk.metadata)


def _validate_registration(source):
    """Revalidate the persisted URL or uploaded format/type before any extraction or paid
    embedding request.
    """
    if source.source_type == KnowledgeSource.SourceType.WEBSITE:
        validate_website_url(source.source_url)
    else:
        name = safe_filename(source.original_filename)
        expected = {'.pdf': 'PDF', '.pptx': 'PPTX', '.docx': 'DOCX'}
        if expected.get(name[name.rfind('.'):]) != source.source_type or not source.file:
            raise IngestionFailure()
        with source.file.storage.open(source.file.name, 'rb') as stream:
            _, source_type = validate_upload(File(stream, name=source.original_filename))
            if source_type != source.source_type:
                raise IngestionFailure()


def _validate_storage(source):
    """Check file storage can open a nonempty source; registered websites need no local
    file.
    """
    if source.source_type != KnowledgeSource.SourceType.WEBSITE:
        with source.file.storage.open(source.file.name, 'rb') as stream:
            if not stream.read(1):
                raise IngestionFailure()


def _verify_vectors(source, count):
    """Require complete chunk coverage and vectors eligible for cosine retrieval.

    Repeated under the final source lock so a vector changed after the first
    verification cannot become published course evidence.
    """
    chunks = DocumentChunk.objects.filter(source=source)
    valid = chunks.annotate(dimensions=models.Func(
        models.F('embedding'), function='vector_dims', output_field=models.IntegerField(),
    ), vector_length=models.Func(
        models.F('embedding'), function='vector_norm', output_field=models.FloatField(),
    )).filter(embedding__isnull=False, embedding_model=EMBEDDING_MODEL_ID,
              dimensions=EMBEDDING_DIMENSIONS, vector_length__gt=0, text__regex=r'\S')
    # pgvector rejects non-finite values. Zero vectors are legal storage values
    # but cannot participate in cosine search, so ingestion must reject them.
    if not count or chunks.count() != count or valid.count() != count:
        raise IngestionFailure()


class _GuardedProvider:
    """Embedding adapter that checks queue ownership around a network wait.

    A lost/replaced database session must not authorize persistence after the call.
    """
    def __init__(self, provider, lock):
        """Wrap an embedding provider with the worker's advisory-lock ownership checks."""
        self.provider = provider
        self.model = provider.model
        self.lock = lock

    def embed_batch(self, texts):
        """Verify the original database session owns the queue before and after an external
        embedding request.
        """
        self.lock.ensure_owned()
        result = self.provider.embed_batch(texts)
        # Detect lost/replaced sessions before returning vectors for persistence.
        self.lock.ensure_owned()
        return result


class IngestionWorker:
    """Sequential backend-owned source preparation with durable stage progress.

    A session advisory lock owns the whole drain/watch loop; source/attempt locks
    protect short stage transactions. Injectable providers keep paid network work
    mockable. Domain failure marks one source FAILED and permits the next job;
    infrastructure/lock failure stops unsafe continuation. INDEXED is published
    only after chunk identity, metadata and cosine-usable vectors pass verification.
    """
    def __init__(self, *, provider=None, on_progress=None):
        """Configure a worker without starting queue or provider work.

        Args:
            provider: Optional embedding adapter; real provider construction is
                deferred until a source reaches embedding generation.
            on_progress: Optional callback(source_id, stage, status) for safe CLI
                progress. Callback exceptions cannot change ingestion state.
        """
        self.provider = provider
        self.on_progress = on_progress
        self.lock = None

    def _progress(self, source_id, stage, status):
        """Emit safe source/stage/status progress without allowing display callback
        failures to change pipeline state.
        """
        if self.on_progress:
            try:
                self.on_progress(source_id, stage, status)
            except Exception:
                # Display/reporting failure cannot change backend-owned ingestion.
                pass

    def _attempt(self, source):
        """Check lock ownership and lock only the PROCESSING source whose attempt UUID
        still matches this worker.
        """
        self.lock.ensure_owned()
        current = KnowledgeSource.objects.select_for_update().filter(
            pk=source.pk, status=KnowledgeSource.Status.PROCESSING,
            ingestion_attempt_id=source.ingestion_attempt_id,
        ).first()
        if current is None:
            raise AttemptCancelled()
        if _identity(current) != _identity(source):
            raise IngestionFailure()
        return current

    def _stage(self, source, stage):
        """Commit the next stage in a short transaction before performing its potentially
        slow work.
        """
        with transaction.atomic():
            current = self._attempt(source)
            current.current_stage = stage
            current.save(update_fields=['current_stage'])
        self._progress(source.pk, stage, KnowledgeSource.Status.PROCESSING)

    def _recover(self):
        """With exclusive queue ownership, mark abandoned PROCESSING sources FAILED so the
        new worker can continue queued sources.
        """
        self.lock.ensure_owned()
        # Exclusive session ownership proves prior conforming workers are gone;
        # do not use a wall-clock timeout that might steal a slow active job.
        with transaction.atomic():
            rows = list(KnowledgeSource.objects.select_for_update().filter(status='PROCESSING'))
            for row in rows:
                row.status = KnowledgeSource.Status.FAILED
                row.failed_stage = row.current_stage or KnowledgeSource.Stage.FILE_VALIDATION
                row.error_message = INTERRUPTED_MESSAGE
                row.processing_completed_at = timezone.now()
                row.ingestion_attempt_id = None
                row.save(update_fields=['status', 'failed_stage', 'error_message',
                                        'processing_completed_at', 'ingestion_attempt_id'])
        return len(rows)

    def _claim(self):
        """Lock the oldest queued source by upload time/UUID, assign a new attempt UUID and
        commit PROCESSING state.
        """
        self.lock.ensure_owned()
        with transaction.atomic():
            source = KnowledgeSource.objects.select_for_update().filter(status='QUEUED').order_by(
                'uploaded_at', 'id').first()
            if source is None:
                return None
            source.status = KnowledgeSource.Status.PROCESSING
            source.current_stage = KnowledgeSource.Stage.FILE_VALIDATION
            source.failed_stage = source.error_message = ''
            source.processing_started_at = timezone.now()
            source.processing_completed_at = None
            source.ingestion_attempt_id = uuid.uuid4()
            source.save(update_fields=['status', 'current_stage', 'failed_stage', 'error_message',
                                      'processing_started_at', 'processing_completed_at', 'ingestion_attempt_id'])
        return source

    def _fail(self, source, stage, message):
        """Record only a safe stage failure for the still-owned attempt; a cancelled
        attempt must not overwrite deletion state.
        """
        with transaction.atomic():
            try:
                current = self._attempt(source)
            except IngestionFailure:
                # Even a changed source identity must be marked failed, never indexed.
                current = KnowledgeSource.objects.select_for_update().get(
                    pk=source.pk, status='PROCESSING', ingestion_attempt_id=source.ingestion_attempt_id)
            current.status = KnowledgeSource.Status.FAILED
            current.current_stage = current.failed_stage = stage
            current.error_message = message
            current.processing_completed_at = timezone.now()
            current.ingestion_attempt_id = None
            current.save(update_fields=['status', 'current_stage', 'failed_stage', 'error_message',
                                        'processing_completed_at', 'ingestion_attempt_id'])
        self._progress(source.pk, stage, KnowledgeSource.Status.FAILED)

    def _pipeline(self, source):
        """Run all nine stages, isolate domain failures, honour cancellation and promote
        INDEXED only after atomic final verification.
        """
        stage = KnowledgeSource.Stage.FILE_VALIDATION
        try:
            self._stage(source, stage)
            _validate_registration(source)
            stage = KnowledgeSource.Stage.FILE_STORAGE
            self._stage(source, stage)
            _validate_storage(source)
            with transaction.atomic():
                current = self._attempt(source)
                current.chunks.all().delete()  # Full restart; historical citation snapshots survive.
            stage = KnowledgeSource.Stage.TEXT_EXTRACTION
            self._stage(source, stage)
            extracted = extract_source(source)
            stage = KnowledgeSource.Stage.CLEANING
            self._stage(source, stage)
            cleaned = clean_extracted_content(extracted)
            stage = KnowledgeSource.Stage.CHUNKING
            self._stage(source, stage)
            drafts = build_chunks(cleaned)
            stage = KnowledgeSource.Stage.METADATA_ATTACHMENT
            self._stage(source, stage)
            with transaction.atomic():
                self._attempt(source)
                stored = _store_chunk_drafts(source, cleaned, drafts)
            expected = [_fingerprint(chunk) for chunk in stored]
            stage = KnowledgeSource.Stage.EMBEDDING_GENERATION
            self._stage(source, stage)
            provider = self.provider if self.provider is not None else OpenAIEmbeddingProvider()
            embed_source_chunks(source, provider=_GuardedProvider(provider, self.lock))
            stage = KnowledgeSource.Stage.VECTOR_INDEXING
            self._stage(source, stage)
            _verify_vectors(source, len(expected))
            stage = KnowledgeSource.Stage.FINAL_VERIFICATION
            self._stage(source, stage)
            with transaction.atomic():
                current = self._attempt(source)
                chunks = list(current.chunks.select_for_update().order_by('chunk_index'))
                if ([_fingerprint(chunk) for chunk in chunks] != expected
                        or [chunk.chunk_index for chunk in chunks] != list(range(len(expected)))
                        or any(not chunk.text.strip() or chunk.metadata.get('source', {}).get('id') != str(source.pk)
                               for chunk in chunks)):
                    raise IngestionFailure()
                _verify_vectors(current, len(expected))
                # INDEXED is the retrieval visibility boundary, not just a progress
                # label: publish it only after text, locations and vectors agree.
                current.status = KnowledgeSource.Status.INDEXED
                current.failed_stage = current.error_message = ''
                current.processing_completed_at = timezone.now()
                current.ingestion_attempt_id = None
                current.save(update_fields=['status', 'failed_stage', 'error_message',
                                            'processing_completed_at', 'ingestion_attempt_id'])
            self._progress(source.pk, stage, KnowledgeSource.Status.INDEXED)
            return KnowledgeSource.Status.INDEXED
        except (QueueError, DatabaseError):
            # Infrastructure failure cannot safely advance/recover on this session.
            raise
        except AttemptCancelled:
            return 'CANCELLED'
        except BaseException as error:
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                try:
                    self._fail(source, stage, INTERRUPTED_MESSAGE)
                except AttemptCancelled:
                    pass
                raise
            if not isinstance(error, Exception):
                raise
            # Domain exceptions have fixed messages; never store raw unexpected errors.
            message = _STAGE_ERRORS[stage]
            if isinstance(error, (ExtractionError, ChunkingError, EmbeddingError)):
                try:
                    message = str(type(error)(error.code))
                except (KeyError, AttributeError, TypeError):
                    pass
            elif isinstance(error, InvalidSourceInput):
                message = ' '.join(text for values in error.errors.values() for text in values)
            try:
                self._fail(source, stage, message)
            except AttemptCancelled:
                return 'CANCELLED'
            return KnowledgeSource.Status.FAILED

    def run(self, *, watch=False, poll_seconds=INGESTION_POLL_SECONDS):
        """Hold the singleton session lock while draining or watching the persistent queue.

        Stage transactions are short, but session ownership spans commits and provider
        calls. Source failures permit the next job; lost locks/database failures stop
        unsafe continuation. Abandoned PROCESSING attempts are first marked FAILED.

        Args:
            watch: Keep polling an empty queue until interrupted, rather than return.
            poll_seconds: Empty-queue wait in watch mode, between 0.1 and 60 seconds.

        Returns:
            QueueResult counts after a non-watch drain. Watch mode does not return
            while waiting for future work.

        Raises:
            QueueError: Busy/lost advisory lock, unsupported database or DB failure.
            ValueError: Polling interval is outside the accepted range.
            KeyboardInterrupt: Worker interrupted; an active attempt is marked
                failed when possible before propagating the interruption.
        """
        if not isinstance(poll_seconds, (int, float)) or not 0.1 <= poll_seconds <= 60:
            raise ValueError('Polling interval must be between 0.1 and 60 seconds.')
        indexed = failed = cancelled = 0
        try:
            with QueueLock() as self.lock:
                interrupted = self._recover()
                while True:
                    source = self._claim()
                    if source is None:
                        if not watch:
                            return QueueResult(indexed, failed, interrupted, cancelled)
                        time.sleep(poll_seconds)
                        continue
                    outcome = self._pipeline(source)
                    if outcome == KnowledgeSource.Status.INDEXED:
                        indexed += 1
                    elif outcome == KnowledgeSource.Status.FAILED:
                        failed += 1
                    else:
                        cancelled += 1
        except DatabaseError:
            raise QueueError('DATABASE') from None
