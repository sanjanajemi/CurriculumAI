"""Two-minute undo, ingestion cancellation and retryable file/database cleanup with
preserved citations.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass
from datetime import timedelta
import logging
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from .models import KnowledgeSource
from .services import _locked_administrator


UNDO_WINDOW = timedelta(minutes=2)
DELETION_POLL_SECONDS = 2.0
DELETION_BATCH_SIZE = 100
logger = logging.getLogger(__name__)

_RESTORABLE = {'QUEUED', 'PROCESSING', 'INDEXED', 'FAILED'}
_CONFLICTS = {
    'NOT_PENDING': 'This source is not pending deletion.',
    'UNDO_EXPIRED': 'The two-minute undo window has expired.',
    'INVALID_STATE': 'The source deletion state is invalid. Please contact the administrator.',
}


class DeletionConflict(Exception):
    """Controlled Deletion Conflict boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__(_CONFLICTS[code])


def _deadline(source):
    """Verify the stored deadline is exactly two minutes after the request; invalid legacy
    metadata cannot enable unsafe cleanup.
    """
    if (source.deletion_requested_at is None or source.delete_after is None
            or source.delete_after != source.deletion_requested_at + UNDO_WINDOW):
        raise DeletionConflict('INVALID_STATE')
    return source.delete_after


def request_deletion(user, source_id):
    """Lock the administrator/source, preserve prior state and set a fixed undo deadline;
    invalidate any old ingestion attempt immediately.
    """
    with transaction.atomic():
        _locked_administrator(user)
        source = KnowledgeSource.objects.select_for_update().get(pk=source_id)
        if source.status == KnowledgeSource.Status.PENDING_DELETION:
            # A repeated request cannot restart or extend the undo window.
            _deadline(source)
            return source
        if source.status not in _RESTORABLE:
            raise DeletionConflict('INVALID_STATE')
        source.status_before_deletion = source.status
        source.status = KnowledgeSource.Status.PENDING_DELETION
        source.deletion_requested_at = timezone.now()
        source.delete_after = source.deletion_requested_at + UNDO_WINDOW
        # Irrevocably invalidate the old worker attempt; undo never resumes it.
        source.ingestion_attempt_id = None
        source.save(update_fields=['status', 'status_before_deletion', 'deletion_requested_at',
                                  'delete_after', 'ingestion_attempt_id'])
        return source


def undo_deletion(user, source_id):
    """Restore a valid prior state strictly before expiry; interrupted processing requeues
    a full restart instead of reviving a stale worker.
    """
    with transaction.atomic():
        _locked_administrator(user)
        source = KnowledgeSource.objects.select_for_update().get(pk=source_id)
        if source.status != KnowledgeSource.Status.PENDING_DELETION:
            raise DeletionConflict('NOT_PENDING')
        # Eligibility ends at the deadline, even when polling/locks postpone the
        # physical cleanup. The browser cannot extend the grace period.
        if timezone.now() >= _deadline(source):
            raise DeletionConflict('UNDO_EXPIRED')
        prior = source.status_before_deletion
        if prior not in _RESTORABLE:
            raise DeletionConflict('INVALID_STATE')
        source.status = KnowledgeSource.Status.QUEUED if prior == 'PROCESSING' else prior
        fields = ['status', 'status_before_deletion', 'deletion_requested_at', 'delete_after']
        if prior == 'PROCESSING':
            # Full restart under the singleton worker. Partial vectors stay hidden.
            source.current_stage = source.failed_stage = source.error_message = ''
            source.processing_started_at = source.processing_completed_at = None
            source.ingestion_attempt_id = None
            fields += ['current_stage', 'failed_stage', 'error_message', 'processing_started_at',
                       'processing_completed_at', 'ingestion_attempt_id']
        source.status_before_deletion = ''
        source.deletion_requested_at = source.delete_after = None
        source.save(update_fields=fields)
        return source


@dataclass(frozen=True)
class DeletionResult:
    """Safe aggregate outcome of one bounded expired-deletion sweep.

    Failed/skipped sources remain persistent retry state rather than being silently
    lost.
    """
    deleted: int = 0
    failed: int = 0
    skipped: int = 0


def _file_reference(source):
    """Refuse unsafe or shared references before touching the database or file."""
    if not source.file:
        return None
    name, storage = source.file.name, source.file.storage
    path = PurePosixPath(name)
    if (not isinstance(name, str) or '\\' in name or path.is_absolute()
            or '..' in path.parts or len(path.parts) < 2 or path.parts[0] != 'knowledge_sources'):
        raise ValueError('Unsafe source storage reference.')
    if KnowledgeSource.objects.exclude(pk=source.pk).filter(file=name).exists():
        raise ValueError('Shared source storage reference.')
    try:
        local_path = Path(storage.path(name)).resolve()
    except NotImplementedError:
        # Remote storage has no filesystem path; still enforce its logical namespace.
        pass
    else:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        source_root = (media_root / 'knowledge_sources').resolve()
        if (not source_root.is_relative_to(media_root) or not local_path.is_relative_to(source_root)
                or local_path == source_root):
            raise ValueError('Unsafe source storage reference.')
    return storage, name


def process_due_deletions(*, limit=DELETION_BATCH_SIZE):
    """One memory-bounded sweep; concurrent workers skip locked rows and recheck expiry.

    Run outside a caller transaction. Each source is a durable transaction. Stage
    database deletion first, then delete storage before committing. Storage failure
    rolls back rows and citation links. If storage succeeds but DB commit fails or
    the process dies, the expired pending row retains the filename for an idempotent
    retry. Undo is already unavailable; a missing file is harmless on retry.

    Returns:
        DeletionResult with deleted, failed and skipped counts for this sweep.

    Raises:
        ValueError for an invalid batch limit. Per-source failures are
        counted/retryable.

    Privacy:
        CASCADE removes source chunks/vectors; SET_NULL keeps historical citation
        snapshots and encrypted messages. No conversation content is read or logged.
    """
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Deletion batch size must be between 1 and 1000.')
    cutoff, cursor = timezone.now(), None
    deleted = failed = skipped = 0
    while True:
        query = KnowledgeSource.objects.filter(status=KnowledgeSource.Status.PENDING_DELETION,
                                                delete_after__lte=cutoff)
        if cursor is not None:
            query = query.filter(models.Q(delete_after__gt=cursor[0])
                                 | models.Q(delete_after=cursor[0], pk__gt=cursor[1]))
        batch = list(query.order_by('delete_after', 'id').values_list('delete_after', 'pk')[:limit])
        if not batch:
            break
        cursor = batch[-1]
        for _, source_id in batch:
            try:
                with transaction.atomic(durable=True):
                    source = KnowledgeSource.objects.select_for_update(skip_locked=True).filter(
                        pk=source_id, status=KnowledgeSource.Status.PENDING_DELETION,
                    ).first()
                    if source is None or timezone.now() < _deadline(source):
                        skipped += 1
                        continue
                    reference = _file_reference(source)
                    # CASCADE removes chunk/vector rows; SET_NULL preserves citations.
                    source.delete()
                    if reference is not None:
                        storage, name = reference
                        storage.delete(name)
                deleted += 1
            except Exception:
                # Keep pending source as retry state; failed rows cannot starve later pages.
                # No raw path, exception, conversation or credentials logged.
                logger.warning('Knowledge source deletion failed; cleanup will retry.')
                failed += 1
    return DeletionResult(deleted, failed, skipped)
