"""Administrator source registration and failed-source retry; registration queues work
without processing it.

Belongs to knowledge.
"""
import logging
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from .file_identity import HASH_CONSTRAINT, binary_already_registered, stream_sha256
from .models import KnowledgeSource
from .validation import validate_title, validate_upload, validate_website_url

logger = logging.getLogger(__name__)


class SourceAccessDenied(Exception):
    """The source mutation requires an authenticated, active staff account."""
    pass


class SourceRetryConflict(Exception):
    """Only a FAILED source can restart ingestion."""
    pass


class DuplicateSource(Exception):
    """A surviving file already reserves these bytes, regardless of its name/status."""
    pass


def _locked_administrator(user):
    """Lock and recheck the authenticated enabled staff account before source mutations."""
    if not user.is_authenticated:
        raise SourceAccessDenied
    administrator = get_user_model().objects.select_for_update().filter(
        pk=user.pk, is_active=True, is_staff=True,
    ).first()
    if administrator is None:
        raise SourceAccessDenied
    return administrator


def register_file(user, upload, *, title=None):
    """Validate/hash a file, reserve its digest, then store and commit QUEUED.

    Uncommitted reservations are invisible to workers. Database uniqueness closes
    concurrent-upload races before storage begins; failures roll back the source
    and clean only storage owned by this attempt. No provider is called here.

    Args:
        user: Session administrator, rechecked under an account row lock.
        upload: Seekable Django upload with a supported filename, size and content.
        title: Optional display title; defaults to the sanitized filename stem.

    Returns:
        Saved KnowledgeSource with private storage reference and QUEUED status.

    Raises:
        InvalidSourceInput: Unsupported/invalid file or title.
        SourceAccessDenied: Caller is not an enabled staff account.
        DuplicateSource: Existing file bytes reserve this digest, including a
            pending deletion or a conflicting concurrent registration.

    Other storage/database errors propagate to the view's safe error boundary.
    Cleanup is best effort because file storage cannot join the SQL transaction.
    """
    original_name, source_type = validate_upload(upload)
    title = validate_title(title if title is not None else PurePosixPath(original_name).stem)
    digest = stream_sha256(upload)
    source = KnowledgeSource(title=title, source_type=source_type, original_filename=original_name,
                             content_hash=digest, status=KnowledgeSource.Status.QUEUED)
    storage = source.file.storage
    candidate = None
    stored_name = None
    storage_started = False
    try:
        with transaction.atomic():
            source.uploaded_by = _locked_administrator(user)
            if binary_already_registered(digest, KnowledgeSource.objects.all()):
                raise DuplicateSource()
            extension = PurePosixPath(original_name).suffix
            generated_name = source.file.field.generate_filename(source, source.pk.hex + extension)
            # Never clean up a preexisting name, even in the unlikely UUID collision case.
            candidate = storage.get_available_name(generated_name)
            source.file.name = candidate
            source.save(force_insert=True)  # Reserve uniqueness before writing a permanent file.
            storage_started = True
            stored_name = storage.save(candidate, upload)
            source.file.name = stored_name
            source.save(update_fields=['file'])
        return source
    except Exception as error:
        # File storage and DB transactions are separate. Remove this attempt's file.
        if storage_started and (stored_name or candidate):
            try:
                storage.delete(stored_name or candidate)
            except Exception:
                logger.warning('Source upload cleanup failed.')
        # Only this named PostgreSQL constraint means duplicate content. Other
        # database failures must retain the existing safe unavailable response.
        if (isinstance(error, IntegrityError)
                and getattr(getattr(error.__cause__, 'diag', None), 'constraint_name', None) == HASH_CONSTRAINT):
            raise DuplicateSource() from None
        raise


def register_website(user, source_url, *, title=None):
    """Validate and register a queued website under an administrator lock without fetching
    it.
    """
    source_url = validate_website_url(source_url)
    title = validate_title(title if title is not None else urlsplit(source_url).hostname)
    with transaction.atomic():
        administrator = _locked_administrator(user)
        return KnowledgeSource.objects.create(
            title=title, source_type=KnowledgeSource.SourceType.WEBSITE, source_url=source_url,
            uploaded_by=administrator, status=KnowledgeSource.Status.QUEUED,
        )


def retry_source(user, source_id):
    """Requeue a FAILED source under administrator/source locks and clear attempt state.

    The worker restarts the full pipeline using the stored source, not a new upload.
    Existing binary identity remains reserved; this function makes no provider call.

    Args:
        user: Session administrator, rechecked under an account row lock.
        source_id: Existing source UUID to lock and requeue.

    Returns:
        KnowledgeSource in QUEUED with stage, error, timing and attempt state reset.

    Raises:
        SourceAccessDenied: Caller is not an enabled administrator.
        KnowledgeSource.DoesNotExist: The source no longer exists.
        SourceRetryConflict: Source is not FAILED.
    """
    with transaction.atomic():
        _locked_administrator(user)
        source = KnowledgeSource.objects.select_for_update().get(pk=source_id)
        if source.status != KnowledgeSource.Status.FAILED:
            raise SourceRetryConflict()
        source.status = KnowledgeSource.Status.QUEUED
        source.current_stage = source.failed_stage = source.error_message = ''
        source.processing_started_at = source.processing_completed_at = None
        source.ingestion_attempt_id = None
        source.save(update_fields=['status', 'current_stage', 'failed_stage', 'error_message',
                                  'processing_started_at', 'processing_completed_at', 'ingestion_attempt_id'])
        return source
