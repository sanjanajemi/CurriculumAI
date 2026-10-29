"""Batch generation before locks, followed by stale-state checks and atomic vector
replacement.

Belongs to knowledge.
"""
from django.db import DatabaseError, transaction

from ..embedding_config import (
    EMBEDDING_BATCH_SIZE, EMBEDDING_MAX_CHUNKS_PER_CALL,
    EMBEDDING_MODEL_ID, EMBEDDING_WRITE_BATCH_SIZE,
)
from ..models import DocumentChunk, KnowledgeSource
from .common import EmbeddingError, validate_text, validate_vectors
from .openai_provider import OpenAIEmbeddingProvider


def embed_texts(texts, *, provider=None):
    """Return validated vectors in input order without storing them.

    Validate every text before any paid request, then batch through the injected
    or OpenAI provider. EmbeddingError hides configuration/provider/vector failures;
    a later failed batch returns no partial result to the caller."""
    if not isinstance(texts, (list, tuple)) or not texts:
        raise EmbeddingError('INVALID_TEXT')
    if len(texts) > EMBEDDING_MAX_CHUNKS_PER_CALL:
        raise EmbeddingError('CHUNK_LIMIT')
    for text in texts:
        validate_text(text)
    provider = OpenAIEmbeddingProvider() if provider is None else provider
    if provider.model != EMBEDDING_MODEL_ID:
        raise EmbeddingError('CONFIGURATION')
    vectors = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start:start + EMBEDDING_BATCH_SIZE]
        try:
            result = provider.embed_batch(batch)
        except EmbeddingError:
            raise
        except Exception:
            raise EmbeddingError('PROVIDER_FAILED') from None
        # Validate at the business boundary, even for non-OpenAI implementations.
        vectors.extend(validate_vectors(result, len(batch)))
    return vectors


def _check_state(source):
    """Refuse direct vector writes to INDEXED or PENDING_DELETION sources so live
    retrieval/deletion state cannot be silently altered.
    """
    if source.status in (KnowledgeSource.Status.INDEXED, KnowledgeSource.Status.PENDING_DELETION):
        raise EmbeddingError('SOURCE_STATE')


def _identity(source):
    """Snapshot source input fields for stale-state comparison after the external embedding
    request.
    """
    return (source.title, source.source_type, source.original_filename, source.file.name, source.source_url)


def _store_embeddings(source_id, chunk_id=None, *, provider=None):
    """Generate vectors outside write locks, then atomically update unchanged chunks.

    Snapshot the source, attempt and chunk IDs/text before calling the provider.
    Recheck them under source/chunk locks so deletion, reprocessing or edits cannot
    receive stale vectors. Return updated chunks; EmbeddingError leaves previous
    embeddings intact on provider, stale-state or database failure."""
    try:
        try:
            source = KnowledgeSource.objects.get(pk=source_id)
        except KnowledgeSource.DoesNotExist:
            raise EmbeddingError('SOURCE_NOT_FOUND') from None
        _check_state(source)
        chunks = DocumentChunk.objects.filter(source_id=source_id)
        if chunk_id is not None:
            chunks = chunks.filter(pk=chunk_id)
        snapshot = list(chunks.order_by('chunk_index').values_list('pk', 'chunk_index', 'text')
                        [:EMBEDDING_MAX_CHUNKS_PER_CALL + 1])
        if not snapshot:
            raise EmbeddingError('SOURCE_NOT_FOUND' if chunk_id is not None else 'EMPTY_CHUNKS')
        if len(snapshot) > EMBEDDING_MAX_CHUNKS_PER_CALL:
            raise EmbeddingError('CHUNK_LIMIT')
        # Provider calls run before the write transaction. Failed batches cannot
        # overwrite old vectors, and network waits do not hold database locks.
        vectors = embed_texts([row[2] for row in snapshot], provider=provider)
        with transaction.atomic():
            try:
                current_source = KnowledgeSource.objects.select_for_update().get(pk=source_id)
            except KnowledgeSource.DoesNotExist:
                raise EmbeddingError('SOURCE_NOT_FOUND') from None
            _check_state(current_source)
            current = list(chunks.select_for_update().order_by('chunk_index')
                           [:EMBEDDING_MAX_CHUNKS_PER_CALL + 1])
            if (_identity(source) != _identity(current_source)
                    or (source.status, source.ingestion_attempt_id) != (
                        current_source.status, current_source.ingestion_attempt_id)
                    or [(row.pk, row.chunk_index, row.text) for row in current] != snapshot):
                raise EmbeddingError('STALE_CHUNKS')
            # All batches succeeded and stale-state checks passed before any write.
            # A later batch/provider failure cannot leave half-replaced embeddings.
            for chunk, vector in zip(current, vectors):
                chunk.embedding = vector
                chunk.embedding_model = EMBEDDING_MODEL_ID
            DocumentChunk.objects.bulk_update(
                current, ['embedding', 'embedding_model'], batch_size=EMBEDDING_WRITE_BATCH_SIZE,
            )
        return tuple(current)
    except DatabaseError:
        raise EmbeddingError('STORAGE_FAILED') from None


def embed_source_chunks(source: KnowledgeSource, *, provider=None) -> tuple[DocumentChunk, ...]:
    """Generate and atomically replace all stored chunk vectors for one source.

    Args:
        source: Persisted source; fresh database state is read using its primary key.
        provider: Optional ordered batch adapter; defaults to OpenAI.

    Returns:
        Updated DocumentChunks in chunk-index order, with IDs/text/state unchanged.

    Raises:
        EmbeddingError: Missing/empty source, disallowed INDEXED/PENDING_DELETION
            state, chunk limit, provider/vector failure, stale data or storage failure.

    Provider batches run before write locks. Only a completely validated result is
    stored; a failed attempt does not replace existing embeddings.
    """
    return _store_embeddings(source.pk, provider=provider)


def embed_chunk(chunk: DocumentChunk, *, provider=None) -> DocumentChunk:
    """Embed one stored chunk using its current database text, not the passed snapshot.

    Args:
        chunk: Saved DocumentChunk identifying the source and row to refresh.
        provider: Optional ordered batch adapter; defaults to OpenAI.

    Returns:
        Updated DocumentChunk without recreating its text or primary key.

    Raises:
        EmbeddingError: Unsaved/missing chunk or the same state, provider, freshness
            and storage failures as embed_source_chunks. Old vectors survive failure.
    """
    if chunk.pk is None:
        raise EmbeddingError('SOURCE_NOT_FOUND')
    return _store_embeddings(chunk.source_id, chunk.pk, provider=provider)[0]
