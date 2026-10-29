"""Restrict conversation queries to the enabled student owner before any ciphertext is
decrypted.

Belongs to chat.
"""

from .models import Conversation


def conversations_for_user(user):
    """Return a lazy owner-scoped Conversation queryset without decrypting content.

    Guests, disabled users and administrators receive an empty queryset. Callers
    must use this scope before serialization/decryption; a conversation UUID alone
    never grants access. This selector neither locks nor writes records.
    """
    if (not user.is_authenticated or not user.is_active
            or user.is_staff or user.is_superuser):
        return Conversation.objects.none()
    return Conversation.objects.filter(
        owner=user, owner__is_active=True, owner__is_staff=False, owner__is_superuser=False,
    )
