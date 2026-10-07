"""Ephemeral question embeddings and exact PostgreSQL cosine-distance search over usable
INDEXED chunks.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
import math
from uuid import UUID

from django.db import DatabaseError, connection, models, transaction
from pgvector.django import CosineDistance

from knowledge.embedding_config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL_ID
from knowledge.embeddings import EmbeddingError, embed_texts
from knowledge.embeddings.common import validate_text, validate_vectors
from knowledge.models import DocumentChunk, KnowledgeSource
from .retrieval_config import RetrievalConfig


class RetrievalStatus(StrEnum):
    """Explicit retrieval status vocabulary shared by validation, persistence and service
    decisions.

    Distinct values preserve the meaning of each lifecycle or response-origin outcome.
    """
    SUCCESS = 'SUCCESS'
    EMPTY_CORPUS = 'EMPTY_CORPUS'
    NO_INDEXED_SOURCES = 'NO_INDEXED_SOURCES'
    NO_SEARCHABLE_CHUNKS = 'NO_SEARCHABLE_CHUNKS'
    NO_RESULTS = 'NO_RESULTS'
    INVALID_QUERY = 'INVALID_QUERY'
    CONFIGURATION_ERROR = 'CONFIGURATION_ERROR'
    EMBEDDING_FAILURE = 'EMBEDDING_FAILURE'
    INVALID_QUERY_VECTOR = 'INVALID_QUERY_VECTOR'
    DATABASE_FAILURE = 'DATABASE_FAILURE'
    INVALID_STORED_DATA = 'INVALID_STORED_DATA'
    RETRIEVAL_FAILURE = 'RETRIEVAL_FAILURE'


_MESSAGES = {
    RetrievalStatus.SUCCESS: 'Course chunks were retrieved. Evidence sufficiency has not been assessed.',
    RetrievalStatus.EMPTY_CORPUS: 'No course sources are currently available.',
    RetrievalStatus.NO_INDEXED_SOURCES: 'No indexed course sources are currently available.',
    RetrievalStatus.NO_SEARCHABLE_CHUNKS: 'Indexed sources have no usable embedded chunks.',
    RetrievalStatus.NO_RESULTS: 'No chunks matched the current retrieval filters.',
    RetrievalStatus.INVALID_QUERY: 'Provide a nonempty question within the embedding input size limit.',
    RetrievalStatus.CONFIGURATION_ERROR: 'Check the backend retrieval and embedding configuration.',
    RetrievalStatus.EMBEDDING_FAILURE: 'The query embedding service is temporarily unavailable.',
    RetrievalStatus.INVALID_QUERY_VECTOR: 'The query embedding did not pass vector validation.',
    RetrievalStatus.DATABASE_FAILURE: 'Course-material search is temporarily unavailable.',
    RetrievalStatus.INVALID_STORED_DATA: 'Stored retrieval data did not pass validation.',
    RetrievalStatus.RETRIEVAL_FAILURE: 'Course retrieval could not be completed. Please try again.',
}


@dataclass(frozen=True)
class RetrievedChunk:
    """Immutable retrieval candidate carrying text, scores and citation locations.

    Similarity equals one minus cosine distance; metadata is copied from source chunks.
    """
    chunk_id: int
    chunk_index: int
    text: str
    source_id: UUID
    source_title: str
    source_type: str
    page_number: int | None
    slide_number: int | None
    locator: str
    distance: float
    similarity: float
    metadata: dict


@dataclass(frozen=True)
class RetrievalOutcome:
    """Structured retrieval status, candidates and a fixed safe explanation.

    SUCCESS provides candidates; only the routing layer judges evidence sufficiency.
    """
    status: RetrievalStatus
    results: tuple[RetrievedChunk, ...]
    message: str


def _outcome(status, results=()):
    """Construct a typed retrieval status/result with its fixed safe explanatory message."""
    return RetrievalOutcome(status=status, results=results, message=_MESSAGES[status])


def _eligible_chunks():
    # The fixed vector(1536) schema rejects incorrect dimensions/nonfinite values.
    # Zero vectors are legal storage values but cannot be used for cosine search.
    """Filter to INDEXED sources and nonblank text with matching nonnull, nonzero-norm,
    correctly dimensioned vectors.
    """
    # Only INDEXED sources are queried so partial, failed or pending-deletion
    # material cannot influence a new student answer.
    return DocumentChunk.objects.filter(
        source__status=KnowledgeSource.Status.INDEXED,
        embedding__isnull=False, embedding_model=EMBEDDING_MODEL_ID,
        text__regex=r'\S',
    ).alias(
        vector_dimensions=models.Func('embedding', function='vector_dims',
                                      output_field=models.IntegerField()),
        vector_length=models.Func('embedding', function='vector_norm',
                                  output_field=models.FloatField()),
    ).filter(vector_dimensions=EMBEDDING_DIMENSIONS, vector_length__gt=0)


def _corpus_state():
    # Savepoints keep a caught database error from poisoning a caller's transaction.
    """Classify empty/no-indexed/no-searchable corpus before paying for a query embedding,
    using a savepoint for safe failures.
    """
    with transaction.atomic():
        if not KnowledgeSource.objects.filter(status=KnowledgeSource.Status.INDEXED).exists():
            return (RetrievalStatus.NO_INDEXED_SOURCES if KnowledgeSource.objects.exists()
                    else RetrievalStatus.EMPTY_CORPUS)
        if not _eligible_chunks().exists():
            return RetrievalStatus.NO_SEARCHABLE_CHUNKS
    return None


def _search(query_vector, config):
    """Reapply current source eligibility, rank exact cosine distance and return bounded
    citation-ready rows with stable tie-breaks.
    """
    with transaction.atomic():
        # Reapply source-status filtering AFTER the network call: a source might
        # have entered pending deletion while the query embedding was generated.
        # Exact cosine distance measures vector direction, not factual correctness.
        # Lower distance ranks first; the returned similarity is 1 - distance.
        ranked = _eligible_chunks().annotate(distance=CosineDistance('embedding', query_vector))
        ranked = ranked.filter(distance__gte=0, distance__lte=2)
        if config.max_distance is not None:
            ranked = ranked.filter(distance__lte=config.max_distance)
        return list(ranked.order_by('distance', 'source_id', 'chunk_index', 'pk').values(
            'pk', 'chunk_index', 'text', 'source_id', 'source__title', 'source__source_type',
            'page_number', 'slide_number', 'locator', 'distance', 'metadata',
        )[:config.top_k])


def retrieve(question: str, *, provider=None, config=None) -> RetrievalOutcome:
    """Search the shared indexed corpus; no question/vector/result is persisted.

    provider uses the existing Phase 10 contract. config overrides the central
    settings for an explicit experiment. SUCCESS means candidates, not evidence
    sufficiency. With no cutoff, even weak/negative similarities are returned.

    Args:
        question: Nonblank question or bounded follow-up query, embedded transiently.
        provider: Optional embedding adapter; tests inject a mock.
        config: RetrievalConfig defining top-k and an optional candidate cutoff.

    Returns:
        RetrievalOutcome with bounded candidates or a distinct fixed failure/empty
        status.

    Effects:
        May call the embedding provider; query text/vector are not permanently
        stored.
        Database reads recheck INDEXED eligibility after that network wait.

    Design:
        Exact cosine distance ranks nearest vectors; similarity = 1 - distance.
        SUCCESS is not proof of sufficient evidence or answer factuality.
    """
    try:
        validate_text(question)
    except EmbeddingError:
        return _outcome(RetrievalStatus.INVALID_QUERY)
    try:
        config = RetrievalConfig.from_settings() if config is None else config
        if not isinstance(config, RetrievalConfig):
            return _outcome(RetrievalStatus.CONFIGURATION_ERROR)
    except (ValueError, TypeError):
        return _outcome(RetrievalStatus.CONFIGURATION_ERROR)
    try:
        if connection.vendor != 'postgresql':
            return _outcome(RetrievalStatus.DATABASE_FAILURE)
        state = _corpus_state()
        if state is not None:
            return _outcome(state)
        try:
            vectors = embed_texts([question], provider=provider)
            query_vector = validate_vectors(vectors, 1)[0]
            if not any(query_vector):
                return _outcome(RetrievalStatus.INVALID_QUERY_VECTOR)
        except EmbeddingError as error:
            status = {'CONFIGURATION': RetrievalStatus.CONFIGURATION_ERROR,
                      'INVALID_RESPONSE': RetrievalStatus.INVALID_QUERY_VECTOR,
                      'INVALID_TEXT': RetrievalStatus.INVALID_QUERY}.get(
                          error.code, RetrievalStatus.EMBEDDING_FAILURE)
            return _outcome(status)
        except Exception:
            return _outcome(RetrievalStatus.EMBEDDING_FAILURE)
        rows = _search(query_vector, config)
        results = []
        for row in rows:
            distance = float(row['distance'])
            if (not math.isfinite(distance) or not 0 <= distance <= 2
                    or not isinstance(row['metadata'], dict) or not row['text'].strip()):
                return _outcome(RetrievalStatus.INVALID_STORED_DATA)
            results.append(RetrievedChunk(
                chunk_id=row['pk'], chunk_index=row['chunk_index'], text=row['text'],
                source_id=row['source_id'], source_title=row['source__title'],
                source_type=row['source__source_type'], page_number=row['page_number'],
                slide_number=row['slide_number'], locator=row['locator'], distance=distance,
                similarity=1.0 - distance, metadata=deepcopy(row['metadata']),
            ))
        return _outcome(RetrievalStatus.SUCCESS, tuple(results)) if results else _outcome(RetrievalStatus.NO_RESULTS)
    except DatabaseError:
        return _outcome(RetrievalStatus.DATABASE_FAILURE)
    except Exception:
        # Never log or return raw query/provider/database exceptions or questions.
        return _outcome(RetrievalStatus.RETRIEVAL_FAILURE)
