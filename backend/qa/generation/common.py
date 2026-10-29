"""Typed grounded prompt, immutable citation snapshots and generated-answer result
contracts.

Belongs to qa.
"""
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from ..generation_config import TIER_1_LABEL


class GenerationError(Exception):
    """Safe grounding, provider, citation or persistence failure identified by a code."""
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__('Course-grounded generation could not be completed.')


class CitationQuoteMismatch(GenerationError):
    """A nonblank quote is not a contiguous substring of its known evidence chunk.

    Retain the public INVALID_CITATION contract while allowing the service to
    distinguish this recoverable condition from unrelated citation failures.
    """
    def __init__(self):
        super().__init__('INVALID_CITATION')


@dataclass(frozen=True)
class GenerationPrompt:
    """Provider-neutral instructions, serialized input and expected JSON schema.

    Structured output is still untrusted and must pass backend response validation.
    """
    instructions: str
    input: str
    schema: dict


class GenerationProvider(Protocol):
    """Injectable JSON generation contract shared by production adapters and mocks.

    The tier service owns grounding/citation validation rather than trusting the
    adapter.
    """
    def generate(self, prompt: GenerationPrompt) -> dict:
        """Provider contract: return an untrusted parsed JSON object for the supplied
        prompt; tier services independently validate it.
        """
        ...


@dataclass(frozen=True)
class CitationSnapshot:
    """Generation-time citation metadata read from actual backend evidence records.

    Markers identify supplied chunks; the model never chooses source IDs or location
    fields.
    """
    marker: str
    position: int
    chunk_id: int
    source_identifier_snapshot: UUID
    source_title_snapshot: str
    source_type_snapshot: str
    original_filename_snapshot: str
    source_url_snapshot: str
    page_number_snapshot: int | None
    slide_number_snapshot: int | None
    locator_snapshot: str

    def record_fields(self):
        # All snapshots originate in backend records, never generated metadata.
        """Translate trusted snapshot attributes into Citation creation fields, excluding
        transient marker/chunk lookup fields.
        """
        return {name: getattr(self, name) for name in self.__dataclass_fields__
                if name not in ('marker', 'chunk_id')}


@dataclass(frozen=True)
class GenerationResult:
    """Validated Tier 1 answer with trusted citation snapshots.

    assistant_message_id is populated only after successful encrypted student
    persistence.
    """
    answer: str
    citations: tuple[CitationSnapshot, ...]
    assistant_message_id: int | None = None
    tier: str = 'TIER_1'
    label: str = TIER_1_LABEL
