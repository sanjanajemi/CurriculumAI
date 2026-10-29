"""Administrator-only adapters for shared password and NEW-mailbox verification.

The role and challenge model are fixed here, never chosen by an HTTP payload.
Existing admin endpoint contracts/session keys remain unchanged.
"""
import secrets
from django.core.mail import send_mail
from . import email_change
from .email_change import PASSWORD_PROOF_LIFETIME, PasswordProofRequired, SameEmail
from .models import AdminEmailChangeVerification

EMAIL_CHANGE_SESSION_KEY = 'admin_email_change'


def confirm_password(user_id, current_password):
    """Establish the administrator's bounded server-session password proof."""
    return email_change.confirm_password(user_id, current_password,
        admin=True, challenge_model=AdminEmailChangeVerification)


def request_email_code(user_id, grant, email):
    """Deliver replacement-mailbox proof using this admin's existing challenge."""
    return email_change.request_email_code(user_id, grant, email,
        admin=True, challenge_model=AdminEmailChangeVerification, send_email=send_mail)


def verify_and_change_email(user_id, grant, code):
    """Consume both proofs and atomically update the same administrator."""
    return email_change.verify_and_change_email(user_id, grant, code,
        admin=True, challenge_model=AdminEmailChangeVerification)
