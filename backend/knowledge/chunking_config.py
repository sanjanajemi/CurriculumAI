"""Provisional character-based chunk parameters and storage batch size; tune before
evaluation.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkingConfig:
    """Validated character-window and safety-budget parameters.

    Defaults are provisional evaluation inputs; characters are not tokenizer tokens.
    """
    size_chars: int = 1200
    overlap_chars: int = 200
    max_chunks: int = 100_000
    max_input_characters: int = 10_000_000
    max_segments: int = 100_000

    def __post_init__(self):
        """Reject noninteger/invalid budgets and require overlap to be nonnegative and
        smaller than chunk size.
        """
        values = (self.size_chars, self.overlap_chars, self.max_chunks,
                  self.max_input_characters, self.max_segments)
        if (any(type(value) is not int for value in values)
                or self.size_chars <= 0 or not 0 <= self.overlap_chars < self.size_chars
                or min(self.max_chunks, self.max_input_characters, self.max_segments) <= 0):
            raise ValueError('Chunk parameters require positive integer limits and 0 <= overlap < size.')


DEFAULT_CHUNKING_CONFIG = ChunkingConfig()
CHUNK_INSERT_BATCH_SIZE = 500
