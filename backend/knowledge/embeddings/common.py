"""Provider-neutral vector contract; float32, finiteness, batch ordering and dimension
validation.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import math
from numbers import Real
import struct
from typing import Protocol, Sequence

from ..embedding_config import EMBEDDING_DIMENSIONS, EMBEDDING_MAX_INPUT_BYTES

_ERRORS = {
    'CONFIGURATION': 'Configure the backend OpenAI key and supported embedding model.',
    'INVALID_TEXT': 'Embedding requires nonempty text within the input size limit.',
    'CHUNK_LIMIT': 'The embedding request exceeds the configured chunk limit.',
    'PROVIDER_FAILED': 'The embedding provider is temporarily unavailable. Please try again.',
    'INVALID_RESPONSE': 'The embedding provider returned an invalid result.',
    'SOURCE_NOT_FOUND': 'The source or chunk is no longer available.',
    'SOURCE_STATE': 'Embeddings cannot be changed for an indexed or pending-deletion source.',
    'STALE_CHUNKS': 'The source chunks changed during embedding. Please try again.',
    'EMPTY_CHUNKS': 'The source has no stored chunks to embed.',
    'STORAGE_FAILED': 'Embeddings could not be stored. Existing embeddings were preserved.',
}


class EmbeddingError(Exception):
    """Controlled Embedding Error boundary failure.
    
    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__(_ERRORS[code])


class EmbeddingProvider(Protocol):
    """Provider-neutral ordered batch-vector interface for production and mocks."""
    model: str

    def embed_batch(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        """Return vectors in input order, or raise EmbeddingError."""
        ...


def validate_text(text):
    """Reject empty, invalid-Unicode or over-budget text before any provider request is
    made.
    """
    try:
        valid = (isinstance(text, str) and bool(text.strip())
                 and len(text.encode('utf-8')) <= EMBEDDING_MAX_INPUT_BYTES)
    except UnicodeError:
        valid = False
    if not valid:
        raise EmbeddingError('INVALID_TEXT')


def validate_vectors(vectors, expected_count):
    """Validate batch length, 1536-dimensional numeric values and finite float32
    representability; return normalized vectors in input order.
    """
    if not isinstance(vectors, (list, tuple)) or len(vectors) != expected_count:
        raise EmbeddingError('INVALID_RESPONSE')
    result = []
    for vector in vectors:
        if not isinstance(vector, (list, tuple)) or len(vector) != EMBEDDING_DIMENSIONS:
            raise EmbeddingError('INVALID_RESPONSE')
        values = []
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, Real):
                raise EmbeddingError('INVALID_RESPONSE')
            try:
                # pgvector uses float32: reject overflow as well as NaN/infinity.
                value = struct.unpack('!f', struct.pack('!f', float(value)))[0]
            except (OverflowError, ValueError, struct.error):
                raise EmbeddingError('INVALID_RESPONSE') from None
            if not math.isfinite(value):
                raise EmbeddingError('INVALID_RESPONSE')
            values.append(value)
        result.append(values)
    return result
