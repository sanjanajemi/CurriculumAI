"""Own-account mutations: account locks, current-password checks and administrator
restrictions.

Belongs to accounts.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.db import IntegrityError, transaction

from .recovery import PasswordFormInvalid, validate_password_form


class AccountAccessDenied(Exception):
    """Controlled Account Access Denied boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class CurrentPasswordInvalid(Exception):
    """Controlled Current Password Invalid boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class EmailUnavailable(Exception):
    """Controlled Email Unavailable boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    pass


class EmailVerificationRequired(Exception):
    """The legacy profile update must not bypass replacement-mailbox verification."""


class AccountDeletionPending(Exception):
    """Own-account identity changes are paused until pending deletion is undone."""


def _locked_account(user_id, *, admin):
    """Lock the caller's enabled account and enforce the requested student/admin role
    before a mutation.
    """
    user = get_user_model().objects.select_for_update().filter(pk=user_id, is_active=True).first()
    if user is None or (admin and not user.is_staff) or (
        not admin and (user.is_staff or user.is_superuser)
    ):
        raise AccountAccessDenied
    return user


def delete_student_account(user_id, current_password):
    """Schedule owner-confirmed deletion; the worker performs the later cascade.

    Keep this service boundary so callers cannot bypass the undo window.
    """
    from .student_account import schedule_deletion
    return schedule_deletion(user_id, current_password)


def update_admin_profile(user_id, data):
    """Retain optional phone updates, but never change an unverified login email.

    Email changes belong exclusively to the password- and mailbox-verified service.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=True)
        fields = []
        if 'email' in data and data['email'] != user.email:
            raise EmailVerificationRequired
        if 'phone_number' in data:
            user.phone_number = data['phone_number']
            fields.append('phone_number')
        if fields:
            try:
                with transaction.atomic():
                    user.save(update_fields=fields)
            except IntegrityError:
                raise EmailUnavailable from None
        return user


def change_admin_password(user_id, current_password, password, password_confirm):
    """Lock this administrator and use Django's current-password and new-password form
    validation before saving a hash.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=True)
        if not user.check_password(current_password):
            raise PasswordFormInvalid({'current_password': ['The current password is incorrect.']})
        if password != password_confirm:
            raise PasswordFormInvalid({'password_confirm': ['The passwords do not match.']})
        if user.check_password(password):
            raise PasswordFormInvalid({'password': ['Your new password must be different from your current password.']})
        form = PasswordChangeForm(user, {
            'old_password': current_password,
            'new_password1': password, 'new_password2': password_confirm,
        })
        validate_password_form(form)
        form.save()
        from .models import AdminEmailChangeVerification
        AdminEmailChangeVerification.objects.filter(user=user).delete()
        return user
