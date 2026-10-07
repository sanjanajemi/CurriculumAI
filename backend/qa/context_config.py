"""Validated recent-turn and character budgets; deployment environment may override
provisional defaults.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass

from django.conf import settings


MAX_GUEST_HISTORY_MESSAGES = 100
DEFAULT_MESSAGES = 6
DEFAULT_CHARACTERS = 6000
DEFAULT_MESSAGE_CHARACTERS = 2000
DEFAULT_RETRIEVAL_CHARACTERS = 1000


@dataclass(frozen=True)
class ContextConfig:
    """Bound recent messages, total/per-message characters and query augmentation.

    Hard ceilings prevent an unbounded conversation from being decrypted or submitted.
    """
    max_messages: int = DEFAULT_MESSAGES
    max_characters: int = DEFAULT_CHARACTERS
    max_message_characters: int = DEFAULT_MESSAGE_CHARACTERS
    retrieval_characters: int = DEFAULT_RETRIEVAL_CHARACTERS

    def __post_init__(self):
        """Enforce hard integer ceilings for turn count, context characters, per-turn
        characters and retrieval augmentation.
        """
        for value, minimum, maximum in (
            (self.max_messages, 1, 20), (self.max_characters, 1, 20000),
            (self.max_message_characters, 1, 5000), (self.retrieval_characters, 0, 2000),
        ):
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError('Invalid conversation context configuration.')

    @classmethod
    def from_settings(cls):
        """Parse optional environment-backed context settings and let the typed
        configuration enforce all bounds.
        """
        values = {}
        for field, name, default in (
            ('max_messages', 'CHAT_CONTEXT_MAX_MESSAGES', DEFAULT_MESSAGES),
            ('max_characters', 'CHAT_CONTEXT_MAX_CHARACTERS', DEFAULT_CHARACTERS),
            ('max_message_characters', 'CHAT_CONTEXT_MAX_MESSAGE_CHARACTERS', DEFAULT_MESSAGE_CHARACTERS),
            ('retrieval_characters', 'CHAT_CONTEXT_RETRIEVAL_CHARACTERS', DEFAULT_RETRIEVAL_CHARACTERS),
        ):
            value = getattr(settings, name, None)
            if value is None:
                value = default
            elif isinstance(value, str) and value.isascii() and value.isdecimal():
                value = int(value)
            values[field] = value
        return cls(**values)
