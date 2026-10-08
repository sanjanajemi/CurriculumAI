"""Three-stage registration: issue a code, verify it, then consume a session-bound grant to
create a user.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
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

from .models import PendingEmailVerification

CODE_LIFETIME = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
MAX_INCORRECT_ATTEMPTS = 5
COMPLETION_LIFETIME = timedelta(minutes=10)
REGISTRATION_SESSION_KEY = 'email_registration'


class InvalidVerification(Exception):
    """Controlled Invalid Verification boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class ResendTooSoon(Exception):
    """Controlled Resend Too Soon boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self, wait):
        """Retain the retry wait in seconds so the API can return a cooldown response."""
        self.wait = wait


class EmailDeliveryUnavailable(Exception):
    """Controlled Email Delivery Unavailable boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


def request_code(email):
    """Lock/create a pending challenge, enforce resend timing and email a securely random
    six-digit code whose database value is hashed.

    Raises:
        ResendTooSoon: The same mailbox is still in its cooldown.
        EmailDeliveryUnavailable: Sending failed; the challenge transaction rolls
        back.

    Database:
        Creates/locks a PendingEmailVerification, never a User. The plaintext code
        exists only for email delivery; a Django password hash is stored.
    """
    email = get_user_model().objects.normalize_email(email)
    with transaction.atomic():
        now = timezone.now()
        pending, _ = PendingEmailVerification.objects.select_for_update().get_or_create(
            email=email, defaults={'expires_at': now, 'resend_after': now}
        )
        now = timezone.now()
        if pending.resend_after > now:
            raise ResendTooSoon(math.ceil((pending.resend_after - now).total_seconds()))
        # A cryptographic generator makes the short code unpredictable; expiry,
        # failed-attempt limits and resend cooldown address its small search space.
        code = f'{secrets.randbelow(1_000_000):06d}'
        pending.code_hash = make_password(code)
        pending.expires_at = now + CODE_LIFETIME
        pending.resend_after = now + RESEND_COOLDOWN
        pending.attempt_count = 0
        pending.verified_at = None
        pending.save()

        if get_user_model().objects.filter(email__iexact=email).exists():
            # Notify the mailbox owner privately; the HTTP response/cooldown is identical.
            body = ('A CurriculumAI account already uses this email address. '
                    'Please log in with your existing email and password. '
                    'If you did not request registration, you can ignore this email.')
        else:
            body = (f'Your CurriculumAI verification code is: {code}\n\n'
                    'It expires in 10 minutes. Do not share this code. '
                    'If you did not request registration, you can ignore this email.')
        try:
            sent = send_mail(
                'CurriculumAI registration', body, settings.DEFAULT_FROM_EMAIL,
                [email], using='default',
            )
            if sent != 1:
                raise EmailDeliveryUnavailable
        except Exception:
            # Roll back the new challenge/resend and return a safe API failure.
            raise EmailDeliveryUnavailable from None


def verify_code(email, code):
    """Consume a valid unexpired code and return a challenge-bound completion grant; commit
    failed-attempt increments before raising.

    Returns:
        A challenge-bound grant dictionary for server-managed session storage.

    Raises:
        InvalidVerification: Missing, expired, consumed or invalid challenge.

    Database:
        Locks the challenge and commits failed-attempt counters before rejection.
        Raising inside that transaction would roll back the abuse safeguard.
    """
    grant = None
    with transaction.atomic():
        pending = PendingEmailVerification.objects.select_for_update().filter(email=email).first()
        now = timezone.now()
        if (pending is not None and pending.verified_at is None and pending.code_hash
                and pending.expires_at > now and pending.attempt_count < MAX_INCORRECT_ATTEMPTS):
            if check_password(code, pending.code_hash):
                pending.verified_at = now
                pending.code_hash = ''  # The successful code is consumed immediately.
                grant = {
                    'id': str(pending.pk), 'email': pending.email,
                    'verified_at': now.isoformat(),
                }
            else:
                pending.attempt_count += 1
                if pending.attempt_count >= MAX_INCORRECT_ATTEMPTS:
                    pending.code_hash = ''
            pending.save()
    # Raise after committing so incorrect-attempt counters survive rejected requests.
    if grant is None:
        raise InvalidVerification
    return grant


def complete_registration(email, password, grant):
    """Match the session grant to the verified challenge and atomically create a user only
    after verification, then consume the challenge.

    Returns:
        The new User; the HTTP completion adapter establishes the Django session.

    Raises:
        InvalidVerification: Grant mismatch, expiry or duplicate account.

    Database:
        Atomically creates the hashed-password User and deletes the verified
        challenge.
    """
    if not isinstance(grant, dict) or grant.get('email') != email:
        raise InvalidVerification
    with transaction.atomic():
        pending = PendingEmailVerification.objects.select_for_update().filter(email=email).first()
        if (pending is None or pending.verified_at is None
                or str(pending.pk) != grant.get('id')
                or pending.verified_at.isoformat() != grant.get('verified_at')
                or pending.verified_at + COMPLETION_LIFETIME <= timezone.now()
                or get_user_model().objects.filter(email__iexact=email).exists()):
            raise InvalidVerification
        try:
            with transaction.atomic():
                # The verified challenge and matching session grant are checked
                # first. Requesting or entering a code never creates a User row.
                user = get_user_model().objects.create_user(email=email, password=password)
        except IntegrityError:
            # Also handle an account created concurrently outside this registration flow.
            raise InvalidVerification from None
        pending.delete()
        return user
