"""Owner-only account settings and durable, reversible deletion scheduling.

Views handle HTTP/CSRF; this layer locks account rows, checks identity proof and
uses Django password hashing. The existing deletion worker runs expired cleanup.
"""
import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.core.mail import send_mail
from django.db import DatabaseError, transaction
from django.utils import timezone

from .account_management import (
    AccountDeletionPending, CurrentPasswordInvalid, EmailVerificationRequired, _locked_account,
)
from .models import PasswordChangeVerification, PendingEmailVerification, StudentEmailChangeVerification
from .recovery import PasswordFormInvalid, validate_password_form
from . import email_change
DELETION_GRACE = timedelta(minutes=2)
logger = logging.getLogger(__name__)


EMAIL_CHANGE_SESSION_KEY = 'student_email_change'


class UndoUnavailable(Exception):
    """There is no pending deletion, or the server's undo deadline has expired."""


def account_details(user):
    """Return the owner's safe sign-in details and server-authoritative undo timing."""
    now = timezone.now()
    deadline = user.deletion_requested_at + DELETION_GRACE if user.deletion_requested_at else None
    return {'email': user.email, 'password_changed_at': user.password_changed_at,
            'deletion_requested_at': user.deletion_requested_at,
            'delete_after': deadline, 'can_undo': bool(deadline and now < deadline),
            'server_time': now}


def _require_editable(user):
    """Prevent identity changes from interfering with an outstanding deletion."""
    if user.deletion_requested_at is not None:
        raise AccountDeletionPending


def change_email(user_id, email, current_password):
    """Reject the old password-only update path; mailbox proof is now mandatory."""
    raise EmailVerificationRequired


def confirm_email_password(user_id, current_password):
    """Require the active student's own current password before issuing browser proof."""
    return email_change.confirm_password(user_id, current_password,
        admin=False, challenge_model=StudentEmailChangeVerification)


def request_email_code(user_id, grant, email):
    """Send only to the replacement mailbox after this student's password confirmation."""
    return email_change.request_email_code(user_id, grant, email,
        admin=False, challenge_model=StudentEmailChangeVerification, send_email=send_mail)


def verify_and_change_email(user_id, grant, code):
    """Consume both proofs; retain the student identity and owned conversations."""
    return email_change.verify_and_change_email(user_id, grant, code,
        admin=False, challenge_model=StudentEmailChangeVerification)


def change_password(user_id, current_password, password, password_confirm):
    """Use current-password proof and Django policy, without requiring mailbox access.

    Lock the owner against deletion/email updates. A real password change updates
    the existing server-controlled timestamp and invalidates temporary proofs.
    The HTTP view rotates the current session hash; other sessions expire.

    Args:
        user_id: Current session student's account ID.
        current_password: Existing-password proof; no mailbox access is required.
        password: Different new password satisfying Django policy.
        password_confirm: New-password confirmation.

    Returns:
        Saved User with a new hash and password_changed_at timestamp.

    Raises:
        AccountAccessDenied: Account is absent, disabled or not a student.
        AccountDeletionPending: Deletion must be undone before identity changes.
        PasswordFormInvalid: Password proof, confirmation or policy fails.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=False)
        _require_editable(user)
        if not user.check_password(current_password):
            raise PasswordFormInvalid({'current_password': ['The current password is incorrect.']})
        if password != password_confirm:
            raise PasswordFormInvalid({'password_confirm': ['The passwords do not match.']})
        if user.check_password(password):
            raise PasswordFormInvalid({'password': ['Your new password must be different from your current password.']})
        form = PasswordChangeForm(user, {
            'old_password': current_password, 'new_password1': password, 'new_password2': password_confirm,
        })
        validate_password_form(form)
        form.save()
        PasswordChangeVerification.objects.filter(user=user).delete()
        StudentEmailChangeVerification.objects.filter(user=user).delete()
        return user


def schedule_deletion(user_id, current_password):
    """Start a two-minute undo window after owner password proof under a row lock.

    Args:
        user_id: Current session student's account ID.
        current_password: Password proof required even for a repeated request.

    Returns:
        User with deletion_requested_at set; repeated requests keep the old deadline.

    Raises:
        AccountAccessDenied: Account is absent, disabled or not a student.
        CurrentPasswordInvalid: Owner password proof fails.

    Clears temporary security proofs but leaves the account/session and chats in
    place during the grace period. The cleanup worker performs the later cascade.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=False)
        if not user.check_password(current_password):
            raise CurrentPasswordInvalid
        # Repeated requests must never postpone a previously agreed deadline.
        if user.deletion_requested_at is None:
            user.deletion_requested_at = timezone.now()
            user.save(update_fields=['deletion_requested_at'])
            PasswordChangeVerification.objects.filter(user=user).delete()
            StudentEmailChangeVerification.objects.filter(user=user).delete()
        return user


def undo_deletion(user_id):
    """Cancel deletion before its deadline, serialized with the cleanup worker."""
    with transaction.atomic():
        user = _locked_account(user_id, admin=False)
        if (user.deletion_requested_at is None
                or timezone.now() >= user.deletion_requested_at + DELETION_GRACE):
            raise UndoUnavailable
        user.deletion_requested_at = None
        user.save(update_fields=['deletion_requested_at'])
        return user


def process_pending_account_deletions(limit=100):
    """Sweep expired non-admin accounts without relying on an open browser.

    Each deletion has its own transaction; row locks serialize undo and cleanup.
    Cascades remove owned encrypted chats, while uploaded source ownership uses
    SET_NULL. Failures remain pending for retry and never log personal details.

    Args:
        limit: Maximum candidate accounts selected for this sweep; the standalone
            deletion command uses the bounded default.

    Returns:
        Tuple (deleted_count, failed_count). Locked or no-longer-eligible candidates
        are skipped; database failures increment failed_count and remain retryable.
    """
    cutoff = timezone.now() - DELETION_GRACE
    candidates = list(get_user_model().objects.filter(
        deletion_requested_at__lte=cutoff, is_staff=False, is_superuser=False,
    ).order_by('deletion_requested_at', 'pk').values_list('pk', flat=True)[:limit])
    deleted = failed = 0
    for user_id in candidates:
        try:
            with transaction.atomic():
                user = get_user_model().objects.select_for_update(skip_locked=True).filter(
                    pk=user_id, deletion_requested_at__lte=cutoff,
                    is_staff=False, is_superuser=False,
                ).first()
                if user is not None:
                    PendingEmailVerification.objects.filter(email=user.email).delete()
                    user.delete()
                    deleted += 1
        except DatabaseError:
            failed += 1
            logger.warning('Pending account cleanup failed; retained for retry.')
    return deleted, failed
