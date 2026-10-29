"""Owner-checked encrypted writes, deterministic chat titles and serialized message
sequence allocation.

Belongs to chat.
"""
import re

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone

from .encryption import encrypt_text, message_content, message_context, title_context
from .models import Conversation, Message
from .selectors import conversations_for_user

TITLE_LIMIT = 80
MESSAGE_LIMIT = 20_000


class InvalidChatInput(Exception):
    """Chat text or response metadata violates the service contract."""
    pass


class ChatAccessDenied(Exception):
    """Guest, disabled or administrator accounts cannot access stored student chats."""
    pass


def _locked_student(user):
    # Account lock first, matching account deletion's lock order; never persist guests.
    """Lock the enabled student's account before conversation locks, matching
    account-deletion lock order and excluding guests/admins.
    """
    if not user.is_authenticated:
        raise ChatAccessDenied
    student = get_user_model().objects.select_for_update().filter(
        pk=user.pk, is_active=True, is_staff=False, is_superuser=False,
    ).first()
    if student is None:
        raise ChatAccessDenied
    return student


def _owned_conversation(user, conversation_id, *, lock=False):
    """Filter by the student's ownership before fetching/optionally locking a conversation;
    foreign and missing IDs both become 404.
    """
    conversations = conversations_for_user(user)
    if lock:
        conversations = conversations.select_for_update(of=('self',))
    conversation = conversations.filter(pk=conversation_id).first()
    if conversation is None:
        raise Http404
    return conversation


def _validate_text(value, *, limit):
    """Accept only nonblank UTF-8-compatible text within the supplied character limit; do
    not rewrite message content.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidChatInput
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise InvalidChatInput from None
    return value


def automatic_title(question):
    """Derive at most twelve words and eighty characters from the first question without
    another AI request.
    """
    words = re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*", question, flags=re.UNICODE)
    title = ' '.join(words[:12])[:TITLE_LIMIT]
    if len(' '.join(words[:12])) > TITLE_LIMIT and ' ' in title:
        title = title.rsplit(' ', 1)[0]
    return title or 'Question'


def create_conversation(user):
    """Create an owned conversation with an encrypted initial title in one transaction.

    Args:
        user: Authenticated student, rechecked under an account row lock.

    Returns:
        Saved Conversation with an encrypted "New chat" title and no messages.

    Raises:
        ChatAccessDenied: Caller is a guest, disabled account or administrator.
        ChatEncryptionError: Encryption/key validation fails; no row is committed.
    """
    with transaction.atomic():
        student = _locked_student(user)
        conversation = Conversation(owner=student)
        conversation.title_ciphertext = encrypt_text('New chat', context=title_context(conversation))
        conversation.save()
        return conversation


def rename_conversation(user, conversation_id, title):
    """Encrypt a validated explicit title and mark it manual so first-question naming
    cannot overwrite it.
    """
    title = _validate_text(title, limit=TITLE_LIMIT).strip()
    with transaction.atomic():
        student = _locked_student(user)
        conversation = _owned_conversation(student, conversation_id, lock=True)
        conversation.title_ciphertext = encrypt_text(title, context=title_context(conversation))
        conversation.title_is_manual = True
        conversation.save(update_fields=['title_ciphertext', 'title_is_manual', 'updated_at'])
        return conversation


def set_conversation_archived(user, conversation_id, *, archived):
    """Archive/restore an owned chat under the existing account/conversation locks.

    Repeated calls are idempotent. Do not rewrite ciphertext, messages, citations
    or activity timestamps: restoring returns the same history in its usual order.
    """
    with transaction.atomic():
        student = _locked_student(user)
        conversation = _owned_conversation(student, conversation_id, lock=True)
        if archived != (conversation.archived_at is not None):
            conversation.archived_at = timezone.now() if archived else None
            conversation.save(update_fields=['archived_at'])
        return conversation


def delete_conversation(user, conversation_id):
    """Lock and delete only the caller's owned conversation, cascading its messages and
    citations.
    """
    with transaction.atomic():
        student = _locked_student(user)
        conversation = _owned_conversation(student, conversation_id, lock=True)
        conversation.delete()


def _append_message(user, conversation_id, content, *, role, tier='', fallback_reason=''):
    """Encrypt and append a turn with a unique zero-based conversation sequence.

    Account then conversation locks prevent concurrent MAX+1 allocation races.
    The first student question also sets an encrypted title unless manually named.
    This internal function receives role/tier metadata from the public wrappers;
    callers must not pass client-selected assistant metadata.

    Args:
        user: Enabled student whose account is locked first.
        conversation_id: Owned conversation UUID, locked before sequence allocation.
        content: Nonblank plaintext within MESSAGE_LIMIT; encrypted before saving.
        role: Server-selected student or assistant role.
        tier: Assistant response tier, or empty for student turns.
        fallback_reason: Known reason for Tier 2 only; otherwise empty.

    Returns:
        Saved Message with a unique zero-based sequence and ciphertext content.

    Raises:
        InvalidChatInput: Message text is invalid.
        ChatAccessDenied: Account is not an enabled student.
        Http404: Conversation is absent or belongs to another owner.
        ChatEncryptionError: Text encryption or key validation fails.

    Database errors also propagate to the safe API/service boundary. Message/title
    writes roll back together; no provider call occurs in this storage service.
    """
    content = _validate_text(content, limit=MESSAGE_LIMIT)
    with transaction.atomic():
        student = _locked_student(user)
        conversation = _owned_conversation(student, conversation_id, lock=True)
        # The conversation lock serializes competing appends; MAX+1 alone would
        # race. The unique SQL constraint is an additional integrity backstop.
        last_sequence = conversation.messages.aggregate(last=Max('sequence'))['last']
        sequence = 0 if last_sequence is None else last_sequence + 1
        message = Message(conversation=conversation, sequence=sequence, role=role,
                          tier=tier, fallback_reason=fallback_reason)
        message.content_ciphertext = encrypt_text(content, context=message_context(message))
        message.save()
        if (role == Message.Role.STUDENT and not conversation.title_is_manual
                and not conversation.messages.filter(role=Message.Role.STUDENT).exclude(pk=message.pk).exists()):
            conversation.title_ciphertext = encrypt_text(automatic_title(content), context=title_context(conversation))
        conversation.save(update_fields=['title_ciphertext', 'updated_at'])
        return message


def append_student_message(user, conversation_id, content):
    """Append a validated encrypted student message without assistant tier or fallback
    metadata.
    """
    return _append_message(user, conversation_id, content, role=Message.Role.STUDENT)


def append_assistant_message(user, conversation_id, content, *, tier, fallback_reason=''):
    """Append a trusted QA result with validated tier/reason metadata; no client write endpoint exists."""
    if not ((tier == Message.Tier.TIER_1 and fallback_reason == '') or
            (tier == Message.Tier.TIER_2 and fallback_reason in Message.FallbackReason.values)):
        raise InvalidChatInput
    return _append_message(user, conversation_id, content, role=Message.Role.ASSISTANT,
                           tier=tier, fallback_reason=fallback_reason)


def conversation_context(user, conversation_id, *, limit=20):
    """Return up to limit recent decrypted turns in chronological order after ownership checks.

    This count-only compatibility helper makes no provider call. The QA pipeline
    uses qa.context.stored_context for both message and character budgets."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise InvalidChatInput
    conversation = _owned_conversation(user, conversation_id)
    messages = list(conversation.messages.select_related('conversation').order_by('-sequence')[:limit])
    return [{'role': message.role, 'content': message_content(message), 'tier': message.tier,
             'fallback_reason': message.fallback_reason} for message in reversed(messages)]
