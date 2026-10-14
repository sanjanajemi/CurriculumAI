"""Django password-reset tokens and forms; generic receipts avoid disclosing account
eligibility.

Belongs to accounts.
"""
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

logger = logging.getLogger(__name__)


class InvalidResetLink(Exception):
    """Controlled Invalid Reset Link boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class PasswordFormInvalid(Exception):
    """Controlled Password Form Invalid boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self, errors):
        """Retain Django password-policy validation messages for the safe API field
        response.
        """
        self.errors = errors


def validate_password_form(form):
    """Translate Django form validation keys into the application's password field names
    while preserving safe validation messages.
    """
    if not form.is_valid():
        names = {'new_password1': 'password', 'new_password2': 'password_confirm',
                 'old_password': 'current_password', '__all__': 'detail'}
        raise PasswordFormInvalid({names.get(key, key): list(values)
                                   for key, values in form.errors.items()})


def request_password_reset(email):
    # Identical cooldown behavior for eligible, disabled and unknown addresses.
    """Apply the same email-keyed cooldown to every request and email Django reset links
    only to eligible accounts.
    """
    key = 'password-reset-email:' + salted_hmac('accounts.password-reset', email).hexdigest()
    # Cache keys need not contain the raw mailbox, and the same cooldown/receipt
    # applies to unknown addresses so this endpoint does not enumerate accounts.
    if not cache.add(key, True, timeout=60):
        return
    for user in PasswordResetForm().get_users(email):
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        # Fragments reach the browser but are omitted from HTTP requests/access logs.
        # React captures this proof in memory and sends it only in API request bodies.
        link = settings.PASSWORD_RESET_CONFIRM_URL + '#' + urlencode({'uid': uid, 'token': token})
        try:
            sent = send_mail(
                'CurriculumAI password reset',
                f'Reset your CurriculumAI password using this link:\n{link}\n\n'
                'This link expires in one hour. If you did not request a reset, ignore this email.',
                settings.DEFAULT_FROM_EMAIL, [user.email], using='default',
            )
            if sent != 1:
                raise RuntimeError
        except Exception:
            cache.delete(key)
            # Keep the HTTP response generic even if only eligible-account delivery fails.
            logger.warning('Password reset email delivery failed.')


def _reset_user(uid, *, lock=False):
    """Decode and bound the user ID, optionally lock it, and reject disabled or
    unusable-password accounts with one safe error.
    """
    try:
        pk = int(force_str(urlsafe_base64_decode(uid)))
        if not 0 < pk <= 2**63 - 1:
            raise ValueError
    except (ValueError, TypeError, UnicodeError, OverflowError):
        raise InvalidResetLink from None
    users = get_user_model().objects
    if lock:
        users = users.select_for_update()
    user = users.filter(pk=pk, is_active=True).first()
    if user is None or not user.has_usable_password():
        raise InvalidResetLink
    return user


def check_reset_link(uid, token):
    """Check Django's time-limited token without mutating the account."""
    user = _reset_user(uid)
    if not default_token_generator.check_token(user, token):
        raise InvalidResetLink


def reset_password(uid, token, password, password_confirm):
    """Lock the account, recheck its token and use SetPasswordForm; a changed password
    invalidates the token and old sessions.
    """
    with transaction.atomic():
        user = _reset_user(uid, lock=True)
        if not default_token_generator.check_token(user, token):
            raise InvalidResetLink
        form = SetPasswordForm(user, {
            'new_password1': password, 'new_password2': password_confirm,
        })
        validate_password_form(form)
        form.save()  # Changing the password hash invalidates this token and old sessions.
