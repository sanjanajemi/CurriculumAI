"""Backend-only Fernet encryption for stored chat titles and messages.

Authenticated payloads include owner/record/field identity to reject copied
ciphertext. Authorised backend processing decrypts plaintext in memory; this is
encryption at rest, not end-to-end encryption.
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
    """Return Fernet ciphertext containing text and its owner/record/field context.

    context binds the payload to the intended record, rejecting ciphertext copied
    elsewhere. Invalid input/key raises ChatEncryptionError without sensitive
    values. The caller enforces ownership and stores the returned bytes."""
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
    """Return plaintext only after Fernet and record-context verification.

    Accept PostgreSQL memoryview or byte buffers. A wrong key, tampering or context
    mismatch raises ChatEncryptionError. Ownership must be checked by the caller;
    encryption authenticity is not an access-control decision."""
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
