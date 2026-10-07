"""Own-account mutations: account locks, current-password checks and administrator
restrictions.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.db import IntegrityError, transaction

from .models import PendingEmailVerification
from .recovery import validate_password_form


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
    """Require the student's current password, remove its pending challenge and
    cascade-delete its owned history.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=False)
        if not user.check_password(current_password):
            raise CurrentPasswordInvalid
        PendingEmailVerification.objects.filter(email=user.email).delete()
        user.delete()


def update_admin_profile(user_id, data):
    """Update only this administrator's supplied profile fields; changing email requires
    the current password and uniqueness.
    """
    with transaction.atomic():
        user = _locked_account(user_id, admin=True)
        fields = []
        if 'email' in data and data['email'] != user.email:
            if not user.check_password(data.get('current_password', '')):
                raise CurrentPasswordInvalid
            if get_user_model().objects.filter(email__iexact=data['email']).exclude(pk=user.pk).exists():
                raise EmailUnavailable
            user.email = data['email']
            fields.append('email')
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
        form = PasswordChangeForm(user, {
            'old_password': current_password,
            'new_password1': password, 'new_password2': password_confirm,
        })
        validate_password_form(form)
        form.save()
        return user
