"""Fernet authenticated encryption with owner/record/field identity inside the
authenticated payload.

Belongs to chat; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import json

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


class ChatEncryptionError(Exception):
    """Do not include ciphertext, keys or plaintext in the exception."""


def _cipher():
    """Construct Fernet from the backend-only encryption key and hide malformed-key details
    behind a safe exception.
    """
    try:
        return Fernet(settings.CHAT_ENCRYPTION_KEY)
    except (AttributeError, ValueError, TypeError):
        raise ChatEncryptionError from None


def encrypt_text(text, *, context):
    """Encode version, record context and plaintext inside one authenticated Fernet payload
    before database storage.

    Args:
        text: UTF-8-compatible plaintext; never log it.
        context: Expected owner/record/field identity included in the encrypted
        payload.

    Returns:
        Authenticated Fernet ciphertext bytes suitable for BinaryField storage.

    Raises:
        ChatEncryptionError: Invalid key, context or text; raw sensitive details are
        hidden.

    Database:
        None. Calling services enforce ownership and persist only the returned
        bytes.
    """
    if not isinstance(text, str) or not isinstance(context, str) or not context:
        raise ChatEncryptionError
    try:
        # Fernet authenticates the entire payload. Putting record identity inside
        # it lets decryption reject valid ciphertext copied to a different record.
        payload = json.dumps({'version': 1, 'context': context, 'text': text},
                             ensure_ascii=False).encode('utf-8')
        return _cipher().encrypt(payload)
    except (UnicodeError, TypeError, ValueError):
        raise ChatEncryptionError from None


def decrypt_text(ciphertext, *, context):
    """Authenticate/decrypt bytes, verify payload version and record context, and return
    plaintext only after every check passes.

    Args:
        ciphertext: Stored bytes, bytearray or PostgreSQL memoryview.
        context: The identity recomputed from the authorized target record.

    Returns:
        Plaintext for temporary backend use after authentication/context checks.

    Raises:
        ChatEncryptionError: Tampering, wrong key, malformed payload or context
        mismatch.

    Security:
        Fernet authenticity alone cannot establish user authorization; owner-scoped
        selectors must run first. The context check rejects copied-record
        ciphertext.
    """
    try:
        # PostgreSQL BinaryField can return memoryview, including in direct SQL checks.
        if not isinstance(ciphertext, (bytes, bytearray, memoryview)):
            raise ChatEncryptionError
        payload = json.loads(_cipher().decrypt(bytes(ciphertext)).decode('utf-8'))
        if (not isinstance(payload, dict) or payload.get('version') != 1
                or payload.get('context') != context or not isinstance(payload.get('text'), str)):
            raise ChatEncryptionError
        return payload['text']
    except (InvalidToken, UnicodeError, TypeError, ValueError):
        raise ChatEncryptionError from None


def title_context(conversation):
    """Bind encrypted title content to its owner, conversation UUID and title field."""
    return f'chat:v1:owner:{conversation.owner_id}:conversation:{conversation.pk}:title'


def message_context(message):
    """Bind encrypted message content to its owner, conversation, sequence and role so
    copied ciphertext is rejected.
    """
    return (f'chat:v1:owner:{message.conversation.owner_id}:conversation:{message.conversation_id}'
            f':message:{message.sequence}:role:{message.role}')


def conversation_title(conversation):
    """Decrypt a title using its expected record context after the caller has enforced
    ownership.
    """
    return decrypt_text(conversation.title_ciphertext, context=title_context(conversation))


def message_content(message):
    """Decrypt one message using its expected record context; ownership must be checked by
    the calling service.
    """
    return decrypt_text(message.content_ciphertext, context=message_context(message))
