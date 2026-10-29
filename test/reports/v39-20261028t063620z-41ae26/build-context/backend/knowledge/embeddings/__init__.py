"""Public service exports for knowledge.embeddings.

Exports keep callers independent of internal implementation filenames.
"""
from .common import EmbeddingError, EmbeddingProvider
from .service import embed_chunk, embed_source_chunks, embed_texts

__all__ = ['EmbeddingError', 'EmbeddingProvider', 'embed_chunk', 'embed_source_chunks', 'embed_texts']
