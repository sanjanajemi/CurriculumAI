"""Administrator source registration and failed-source retry; registration queues work
without processing it.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import logging
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.db import transaction

from .models import KnowledgeSource
from .validation import validate_title, validate_upload, validate_website_url

logger = logging.getLogger(__name__)


class SourceAccessDenied(Exception):
    """Controlled Source Access Denied boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class SourceRetryConflict(Exception):
    """Controlled Source Retry Conflict boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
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
    """Validate one upload, save it under a UUID name and create a queued record; clean
    only this attempt's storage object on failure.
    """
    original_name, source_type = validate_upload(upload)
    title = validate_title(title if title is not None else PurePosixPath(original_name).stem)
    source = KnowledgeSource(title=title, source_type=source_type, original_filename=original_name,
                             status=KnowledgeSource.Status.QUEUED)
    storage = source.file.storage
    candidate = None
    stored_name = None
    try:
        with transaction.atomic():
            source.uploaded_by = _locked_administrator(user)
            extension = PurePosixPath(original_name).suffix
            generated_name = source.file.field.generate_filename(source, source.pk.hex + extension)
            # Never clean up a preexisting name, even in the unlikely UUID collision case.
            candidate = storage.get_available_name(generated_name)
            stored_name = storage.save(candidate, upload)
            source.file.name = stored_name
            source.save()
        return source
    except Exception:
        # File storage and DB transactions are separate. Remove this attempt's file.
        if stored_name or candidate:
            try:
                storage.delete(stored_name or candidate)
            except Exception:
                logger.warning('Source upload cleanup failed.')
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
    """Requeue only one FAILED source; the worker restarts the complete pipeline."""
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
