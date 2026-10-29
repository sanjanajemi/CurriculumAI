"""Bounded owner-scoped decrypted excerpts and conservative student-only follow-up query
augmentation.

Belongs to qa.
"""
from dataclasses import dataclass, field
import re

from chat.encryption import message_content
from chat.models import Message
from chat.services import MESSAGE_LIMIT, _owned_conversation
from knowledge.embedding_config import EMBEDDING_MAX_INPUT_BYTES
from .context_config import ContextConfig, MAX_GUEST_HISTORY_MESSAGES


class ContextError(Exception):
    """Safe invalid-history or context-configuration error identified by a code."""
    def __init__(self, code='INVALID_CONTEXT'):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__('Conversation context could not be prepared.')


@dataclass(frozen=True)
class ContextTurn:
    """Bounded plaintext excerpt retained temporarily in backend memory.

    Content is excluded from the dataclass repr to reduce accidental history disclosure.
    """
    role: str
    content: str = field(repr=False)
    truncated: bool = False


@dataclass(frozen=True)
class ContextWindow:
    """Validated chronological recent turns separate from course evidence.

    The window carries its budgets and never gives prior assistant claims evidence
    status.
    """
    turns: tuple[ContextTurn, ...] = field(default=(), repr=False)
    config: ContextConfig = field(default_factory=ContextConfig)

    def __post_init__(self):
        """Validate every typed role/excerpt and enforce both the turn-count and
        total-character budget.
        """
        if (not isinstance(self.config, ContextConfig) or not isinstance(self.turns, tuple)
                or len(self.turns) > self.config.max_messages):
            raise ContextError()
        for turn in self.turns:
            if (not isinstance(turn, ContextTurn) or turn.role not in ('user', 'assistant')
                    or type(turn.truncated) is not bool):
                raise ContextError()
            _text(turn.content, self.config.max_message_characters)
        if self.character_count > self.config.max_characters:
            raise ContextError()

    @property
    def character_count(self):
        """Count only excerpt content characters; serialized JSON/prompt overhead is
        bounded separately during prompt construction.
        """
        return sum(len(turn.content) for turn in self.turns)

    def as_prompt_data(self):
        """Return only bounded roles, plaintext excerpts and truncation flags, excluding
        account IDs and ciphertext.
        """
        return [{'role': t.role, 'content': t.content, 'truncated': t.truncated} for t in self.turns]


def context_configuration(config=None):
    """Load or validate the typed context configuration and translate invalid settings to a
    safe context error.
    """
    try:
        config = ContextConfig.from_settings() if config is None else config
        if not isinstance(config, ContextConfig):
            raise ValueError
        return config
    except (ValueError, TypeError):
        raise ContextError('CONTEXT_CONFIGURATION') from None


def _text(value, limit=MESSAGE_LIMIT):
    """Validate nonblank, bounded, UTF-8-compatible context text without rewriting its
    content.
    """
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ContextError()
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise ContextError() from None
    return value


def _bounded(newest_first, config):
    """Stop before reading/decrypting another row once the budget is exhausted."""
    turns, remaining = [], config.max_characters
    iterator = iter(newest_first)
    while remaining > 0 and len(turns) < config.max_messages:
        try:
            role, content = next(iterator)
        except StopIteration:
            break
        _text(content)
        excerpt = content[:min(remaining, config.max_message_characters)]
        if not excerpt.strip():
            continue
        turns.append(ContextTurn(role, excerpt, len(excerpt) < len(content)))
        remaining -= len(excerpt)
    return ContextWindow(tuple(reversed(turns)), config)


def guest_context(history=None, *, config=None):
    """Build a bounded, chronological context window without database access.

    Args:
        history: Prior dictionaries with exactly role/content keys and user or
            assistant roles; excludes the current question. None means no history.
        config: Optional ContextConfig controlling excerpt and message budgets.

    Returns:
        ContextWindow of recent excerpts; older entries outside the selected tail
        are not inspected. No guest history is persisted.

    Raises:
        ContextError: Invalid history, selected text or configuration.
    """
    config = context_configuration(config)
    history = () if history is None else history
    if not isinstance(history, (list, tuple)) or len(history) > MAX_GUEST_HISTORY_MESSAGES:
        raise ContextError()

    def recent():
        """Validate only the selected recent tail of in-memory guest turns and yield it
        newest first for bounded processing.
        """
        for item in reversed(history[-config.max_messages:]):
            if (not isinstance(item, dict) or set(item) != {'role', 'content'}
                    or item['role'] not in ('user', 'assistant')):
                raise ContextError()
            yield item['role'], item['content']
    return _bounded(recent(), config)


def stored_context(user, conversation_id, *, before_message_id, config=None):
    """Decrypt only bounded recent history preceding an owner-authorized turn.

    Args:
        user: Student whose ownership scopes the conversation query.
        conversation_id: Conversation UUID, never an authorization credential.
        before_message_id: Student message anchoring the exclusive sequence cutoff.
        config: Optional ContextConfig limiting selected rows and plaintext excerpts.

    Returns:
        ContextWindow in chronological order, excluding the anchor and later turns.

    Raises:
        ContextError: Missing student anchor or invalid context/configuration.
        Http404: Conversation is absent or outside the student ownership scope.
        ChatEncryptionError: A selected encrypted message cannot be authenticated.

    Plaintext exists temporarily in backend memory; this function writes no rows.
    """
    config = context_configuration(config)
    conversation = _owned_conversation(user, conversation_id)
    anchor = conversation.messages.filter(pk=before_message_id, role=Message.Role.STUDENT).first()
    if anchor is None:
        raise ContextError('INVALID_CHAT_CONTEXT')
    # Query only the recent tail before the current question. Lazy decryption in
    # recent() below stops once _bounded exhausts its count/character budgets.
    rows = (conversation.messages.filter(sequence__lt=anchor.sequence)
            .select_related('conversation').order_by('-sequence')[:config.max_messages])

    def recent():
        """Decrypt selected owner-authorized prior messages lazily so exhausted budgets do
        not decrypt more history.
        """
        for row in rows:
            role = 'user' if row.role == Message.Role.STUDENT else 'assistant'
            yield role, message_content(row)
    return _bounded(recent(), config)


def prompt_context(context):
    """Only typed, already bounded server excerpts may enter generation prompts."""
    if context is None:
        return []
    if not isinstance(context, ContextWindow):
        raise ContextError()
    return context.as_prompt_data()


# Deliberately conservative English follow-up heuristic, not an LLM rewrite.
_FOLLOW_UP = re.compile(
    r'\b(that|this|it|them|those|previous|above|again|simpler|simply|continue)\b'
    r'|^(why|how|explain more|tell me more|another example|give an example)\s*[?.!]*$', re.I)


def retrieval_query(question, context):
    """Keep the current question verbatim first; append bounded student context only.

    Assistant claims never enter query augmentation. Generation independently
    receives the original question, not this ephemeral embedding input.
    """
    if not context.turns or not _FOLLOW_UP.search(question) or not context.config.retrieval_characters:
        return question
    remaining = context.config.retrieval_characters
    previous = []
    for turn in reversed(context.turns):
        if turn.role == 'user' and remaining:
            excerpt = turn.content[:remaining]
            previous.append(excerpt)
            remaining -= len(excerpt)
    if not previous:
        return question
    prefix = '\n\nPrevious student questions (context only):\n'
    extra = prefix + '\n'.join(reversed(previous))
    available = EMBEDDING_MAX_INPUT_BYTES - len(question.encode('utf-8'))
    # Never shorten the student's current question to make room for history.
    if available <= len(prefix.encode('utf-8')):
        return question
    extra = extra.encode('utf-8')[:available].decode('utf-8', errors='ignore')
    return question + extra
