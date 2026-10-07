"""Restrict conversation queries to the enabled student owner before any ciphertext is
decrypted.

Belongs to chat; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from .models import Conversation


def conversations_for_user(user):
    """Scope queries before decryption or object permission checks."""
    if (not user.is_authenticated or not user.is_active
            or user.is_staff or user.is_superuser):
        return Conversation.objects.none()
    return Conversation.objects.filter(
        owner=user, owner__is_active=True, owner__is_staff=False, owner__is_superuser=False,
    )
