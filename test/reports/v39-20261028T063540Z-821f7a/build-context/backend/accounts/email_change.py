"""Shared password-confirmed email changes for role-specific account services.

Views enforce session/CSRF permissions. This service locks the session owner's
account, binds a short-lived grant to that browser and consumes a hashed mailbox
challenge atomically. It never creates a User or depends on access to the old email.
"""
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .account_management import AccountDeletionPending, CurrentPasswordInvalid, EmailUnavailable, _locked_account
from .models import PasswordChangeVerification
from .registration import (
    CODE_LIFETIME, MAX_INCORRECT_ATTEMPTS, RESEND_COOLDOWN,
    EmailDeliveryUnavailable, InvalidVerification, ResendTooSoon,
)

# Bounded password proof leaves time to enter the replacement address and its code.
PASSWORD_PROOF_LIFETIME = timedelta(minutes=20)


class PasswordProofRequired(Exception):
    """Missing/expired browser proof; the caller must confirm the current password."""


class SameEmail(Exception):
    """The replacement must differ from the current canonical sign-in address."""


def _locked_owner(user_id, *, admin):
    """Role-specific wrappers choose authority; the browser cannot supply this flag.

    Serialize student email changes with deletion so a pending account cannot
    change identity while the cleanup worker is considering its deadline.
    """
    user = _locked_account(user_id, admin=admin)
    if not admin and user.deletion_requested_at is not None:
        raise AccountDeletionPending
    return user


def _grant_hash(grant, *, admin):
    """Store only an HMAC of the random server-session grant, never the bearer value."""
    return salted_hmac('accounts.admin-email-change' if admin else 'accounts.student-email-change', grant, algorithm='sha256').hexdigest()


def confirm_password(user_id, current_password, *, admin, challenge_model):
    """Check Django password proof and replace this owner's browser-bound grant.

    Args:
        user_id: Session owner's account ID; never selected from an HTTP payload.
        current_password: Plaintext proof checked with Django's password hasher.
        admin: Role fixed by the calling student/administrator service wrapper.
        challenge_model: Corresponding role-specific email-verification model.

    Returns:
        Opaque grant for server session storage only, never the HTTP response body.

    Raises:
        CurrentPasswordInvalid: Password proof fails.
        AccountAccessDenied: Account is disabled, absent or has the wrong role.
        AccountDeletionPending: A student has an outstanding deletion request.

    Replaces challenge proof under an account lock, storing only the grant HMAC
    and password-hash snapshot. A previous resend deadline survives reconfirmation
    to prevent cooldown bypass; no plaintext password is recorded.
    """
    with transaction.atomic():
        user = _locked_owner(user_id, admin=admin)
        if not user.check_password(current_password):
            raise CurrentPasswordInvalid
        previous = challenge_model.objects.filter(user=user).first()
        grant = secrets.token_urlsafe(32)
        challenge_model.objects.update_or_create(user=user, defaults={
            'current_email': user.email, 'auth_hash': user.get_session_auth_hash(),
            'grant_hash': _grant_hash(grant, admin=admin), 'password_verified_until': timezone.now() + PASSWORD_PROOF_LIFETIME,
            'email': '', 'code_hash': '', 'expires_at': None, 'attempt_count': 0,
            'resend_after': previous.resend_after if previous else None,
        })
        return grant


def _challenge(user, grant, *, admin, challenge_model):
    """Check owner, browser, password/identity snapshots and server expiry under a lock."""
    challenge = challenge_model.objects.filter(user=user).first()
    if (not isinstance(grant, str) or not grant or challenge is None
            or challenge.password_verified_until <= timezone.now()
            or challenge.current_email != user.email
            or not constant_time_compare(challenge.auth_hash, user.get_session_auth_hash())
            or not constant_time_compare(challenge.grant_hash, _grant_hash(grant, admin=admin))):
        raise PasswordProofRequired
    return challenge


def _validate_replacement(user, email):
    """Enforce canonical identity/uniqueness again at completion, handling intervening signups."""
    if email == user.email:
        raise SameEmail
    if get_user_model().objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
        raise EmailUnavailable


def request_email_code(user_id, grant, email, *, admin, challenge_model, send_email=send_mail):
    """Email a securely random six-digit code only after password confirmation.

    Args:
        user_id: Session owner's account ID.
        grant: Opaque proof retained in this browser's server-managed session.
        email: Validated replacement address; canonicalized and uniqueness-checked.
        admin: Role fixed by the caller's service wrapper.
        challenge_model: Role-specific challenge model selected by that wrapper.
        send_email: Injectable synchronous mail sender; tests use an isolated backend.

    Returns:
        Receipt with detail, server_time, expires_at and resend_after; no code/hash.

    Raises:
        PasswordProofRequired: Missing, stale or mismatched password grant.
        SameEmail: Replacement is the current canonical address.
        EmailUnavailable: Another account already uses the replacement.
        ResendTooSoon: Challenge is still in its resend cooldown.
        EmailDeliveryUnavailable: Delivery failed; challenge and cooldown roll back.

    Owner/role and pending-deletion errors also propagate from _locked_owner.
    Sending occurs under the account transaction. Service logs omit codes, but
    the development console mailer prints email bodies.
    """
    email = get_user_model().objects.normalize_email(email)
    with transaction.atomic():
        user = _locked_owner(user_id, admin=admin)
        challenge = _challenge(user, grant, admin=admin, challenge_model=challenge_model)
        _validate_replacement(user, email)
        now = timezone.now()
        if challenge.resend_after and challenge.resend_after > now:
            raise ResendTooSoon(math.ceil((challenge.resend_after - now).total_seconds()))
        code = f'{secrets.randbelow(1_000_000):06d}'
        challenge.email = email
        challenge.code_hash = make_password(code)
        challenge.expires_at = now + CODE_LIFETIME
        challenge.resend_after = now + RESEND_COOLDOWN
        challenge.attempt_count = 0
        challenge.save()
        try:
            sent = send_email('CurriculumAI email address change',
                f'Your new-email verification code is: {code}\n\n'
                'It expires in 10 minutes. Do not share it. '
                'This verifies your replacement sign-in email for CurriculumAI.',
                settings.DEFAULT_FROM_EMAIL, [email], using='default')
            if sent != 1:
                raise EmailDeliveryUnavailable
        except Exception:
            # A safe error replaces SMTP details and the unsuccessful send consumes no cooldown.
            raise EmailDeliveryUnavailable from None
        return {'detail': 'Verification code sent to your new email address.',
                'server_time': now, 'expires_at': challenge.expires_at,
                'resend_after': challenge.resend_after}


def verify_and_change_email(user_id, grant, code, *, admin, challenge_model):
    """Consume mailbox proof and change the same account's login email in one transaction.

    Args:
        user_id: Session owner's account ID.
        grant: Password-proof grant from the server-managed browser session.
        code: Submitted six-digit replacement-mailbox code.
        admin: Role fixed by the calling service wrapper.
        challenge_model: Matching role-specific challenge table.

    Returns:
        Updated User, retaining its ID, role, password and owned records. The view
        removes the consumed grant from session state.

    Raises:
        PasswordProofRequired: Browser/identity/password proof is no longer valid.
        InvalidVerification: Code is missing, expired, wrong or attempt-limited.
        EmailUnavailable: Replacement was taken, including a uniqueness race.
        SameEmail: Replacement now equals the account's canonical email.

    Owner/role and pending-deletion errors also propagate from _locked_owner.
    The account lock serializes proof mutations. Wrong-attempt increments commit
    before rejection; successful identity update and challenge deletion are atomic.
    """
    changed = None
    with transaction.atomic():
        user = _locked_owner(user_id, admin=admin)
        challenge = _challenge(user, grant, admin=admin, challenge_model=challenge_model)
        if (challenge.email and challenge.code_hash and challenge.expires_at
                and challenge.expires_at > timezone.now()
                and challenge.attempt_count < MAX_INCORRECT_ATTEMPTS):
            if check_password(code, challenge.code_hash):
                _validate_replacement(user, challenge.email)
                user.email = challenge.email
                try:
                    with transaction.atomic():
                        user.save(update_fields=['email'])
                except IntegrityError:
                    raise EmailUnavailable from None
                challenge.delete()
                if not admin:
                    PasswordChangeVerification.objects.filter(user=user).delete()
                changed = user
            else:
                challenge.attempt_count += 1
                if challenge.attempt_count >= MAX_INCORRECT_ATTEMPTS:
                    challenge.code_hash = ''
                challenge.save(update_fields=['attempt_count', 'code_hash', 'updated_at'])
    if changed is None:
        raise InvalidVerification
    return changed
