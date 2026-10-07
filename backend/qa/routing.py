"""Separate evidence heuristic and routing reasons; technical failure is never labelled
insufficient evidence.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from copy import deepcopy
from dataclasses import dataclass
from enum import StrEnum
import math

from .retrieval import RetrievedChunk, RetrievalOutcome, RetrievalStatus, retrieve
from .routing_config import ROUTING_RULE_ID, RoutingConfig


class RoutingOutcome(StrEnum):
    """Explicit routing outcome vocabulary shared by validation, persistence and service
    decisions.

    Distinct values preserve the meaning of each lifecycle or response-origin outcome.
    """
    TIER_1 = 'TIER_1'
    TIER_2_INSUFFICIENT_EVIDENCE = 'TIER_2_INSUFFICIENT_EVIDENCE'
    TIER_2_RETRIEVAL_FAILURE = 'TIER_2_RETRIEVAL_FAILURE'
    TIER_2_EMPTY_CORPUS = 'TIER_2_EMPTY_CORPUS'


class FallbackReason(StrEnum):
    """Explicit fallback reason vocabulary shared by validation, persistence and service
    decisions.

    Distinct values preserve the meaning of each lifecycle or response-origin outcome.
    """
    INSUFFICIENT_EVIDENCE = 'INSUFFICIENT_EVIDENCE'
    RETRIEVAL_FAILURE = 'RETRIEVAL_FAILURE'
    EMPTY_CORPUS = 'EMPTY_CORPUS'


_MESSAGES = {
    RoutingOutcome.TIER_1: 'Course evidence meets the provisional routing rule.',
    RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE: 'Retrieved course evidence does not meet the provisional routing rule.',
    RoutingOutcome.TIER_2_RETRIEVAL_FAILURE: 'Course retrieval or routing could not be completed.',
    RoutingOutcome.TIER_2_EMPTY_CORPUS: 'No usable indexed course material is currently available.',
}
_EMPTY_STATUSES = frozenset((RetrievalStatus.EMPTY_CORPUS, RetrievalStatus.NO_INDEXED_SOURCES,
                            RetrievalStatus.NO_SEARCHABLE_CHUNKS))
_FAILURE_STATUSES = frozenset((RetrievalStatus.INVALID_QUERY, RetrievalStatus.CONFIGURATION_ERROR,
                              RetrievalStatus.EMBEDDING_FAILURE, RetrievalStatus.INVALID_QUERY_VECTOR,
                              RetrievalStatus.DATABASE_FAILURE, RetrievalStatus.INVALID_STORED_DATA,
                              RetrievalStatus.RETRIEVAL_FAILURE))


class InvalidEvidence(ValueError):
    """Controlled Invalid Evidence boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        super().__init__('Retrieved evidence did not pass validation.')


@dataclass(frozen=True)
class EvidenceAssessment:
    """Pure heuristic assessment of validated retrieval candidate scores.

    Qualifying chunks and the rule/threshold are retained for traceable generation.
    """
    sufficient: bool
    best_similarity: float | None
    candidate_count: int
    qualifying_chunks: tuple[RetrievedChunk, ...]
    threshold: float
    rule_id: str = ROUTING_RULE_ID


@dataclass(frozen=True)
class RoutingDecision:
    """Explicit Tier 1/Tier 2 decision preserving the reason for fallback.

    Empty corpus, insufficient evidence and technical failure remain distinguishable.
    """
    outcome: RoutingOutcome
    tier: int
    fallback_reason: FallbackReason | None
    retrieval_status: RetrievalStatus | None
    threshold: float | None
    best_similarity: float | None
    candidate_count: int
    evidence: tuple[RetrievedChunk, ...]
    failure_code: str | None
    message: str
    rule_id: str = ROUTING_RULE_ID

def _config(config):
    """Accept only validated RoutingConfig values, loading the central threshold when no
    explicit override is supplied.
    """
    config = RoutingConfig.from_settings() if config is None else config
    if not isinstance(config, RoutingConfig):
        raise ValueError('Invalid routing configuration.')
    return config


def evaluate_evidence(chunks, *, config=None) -> EvidenceAssessment:
    """Require at least one valid candidate at/above the provisional threshold.

    Inspect ALL scores, not just the first row. Malformed evidence raises a fixed
    domain error, never an insufficient-evidence result. No database/LLM is used.

    Returns:
        EvidenceAssessment with the best score and independently copied qualifying
        chunks.

    Raises:
        InvalidEvidence: Malformed scores/text/metadata, rather than insufficient
        evidence.
        ValueError: Invalid routing configuration.

    Effects:
        Pure in-memory validation; no database/provider call. The initial threshold
        is a provisional heuristic and must be calibrated before formal evaluation.
    """
    config = _config(config)
    if not isinstance(chunks, (tuple, list)):
        raise InvalidEvidence()
    best = None
    qualifying = []
    for chunk in chunks:
        if not isinstance(chunk, RetrievedChunk):
            raise InvalidEvidence()
        try:
            valid = (type(chunk.similarity) in (int, float) and type(chunk.distance) in (int, float)
                     and math.isfinite(chunk.similarity) and math.isfinite(chunk.distance)
                     and -1 <= chunk.similarity <= 1 and 0 <= chunk.distance <= 2
                     and math.isclose(chunk.similarity, 1 - chunk.distance, rel_tol=0, abs_tol=1e-6)
                     and isinstance(chunk.text, str) and bool(chunk.text.strip())
                     and isinstance(chunk.metadata, dict))
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise InvalidEvidence()
        best = chunk.similarity if best is None else max(best, chunk.similarity)
        # This is a provisional relevance heuristic, not a confidence probability
        # or proof that the chunk supports every claim in a possible answer.
        if chunk.similarity >= config.min_similarity:
            qualifying.append(deepcopy(chunk))
    return EvidenceAssessment(bool(qualifying), best, len(chunks), tuple(qualifying), config.min_similarity)


def _decision(outcome, *, status=None, threshold=None, assessment=None, failure_code=None):
    """Construct the structured tier/reason/evidence decision; only Tier 1 retains
    qualifying course chunks.
    """
    return RoutingDecision(
        outcome=outcome, tier=1 if outcome == RoutingOutcome.TIER_1 else 2,
        fallback_reason={
            RoutingOutcome.TIER_1: None,
            RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE: FallbackReason.INSUFFICIENT_EVIDENCE,
            RoutingOutcome.TIER_2_RETRIEVAL_FAILURE: FallbackReason.RETRIEVAL_FAILURE,
            RoutingOutcome.TIER_2_EMPTY_CORPUS: FallbackReason.EMPTY_CORPUS,
        }[outcome],
        retrieval_status=status, threshold=threshold,
        best_similarity=assessment.best_similarity if assessment else None,
        candidate_count=assessment.candidate_count if assessment else 0,
        evidence=assessment.qualifying_chunks if outcome == RoutingOutcome.TIER_1 else (),
        failure_code=failure_code, message=_MESSAGES[outcome],
    )


def route_retrieval(result: RetrievalOutcome, *, config=None) -> RoutingDecision:
    """Route an existing retrieval outcome without searching again or generating.

    Returns:
        RoutingDecision preserving Tier 1, insufficiency, technical failure or empty
        corpus.

    Effects:
        No database, provider or persistence work. Only SUCCESS candidates undergo
        evidence assessment; failed retrieval cannot be labelled weak evidence.
    """
    failure = RoutingOutcome.TIER_2_RETRIEVAL_FAILURE
    try:
        config = _config(config)
    except (ValueError, TypeError, OverflowError):
        return _decision(failure, failure_code='ROUTING_CONFIGURATION')
    threshold = config.min_similarity
    if not isinstance(result, RetrievalOutcome) or not isinstance(result.status, RetrievalStatus):
        return _decision(failure, threshold=threshold, failure_code='INVALID_RETRIEVAL_RESULT')
    status = result.status
    # Never evaluate or reuse results/message attached to non-success outcomes.
    if status in _EMPTY_STATUSES:
        return _decision(RoutingOutcome.TIER_2_EMPTY_CORPUS, status=status, threshold=threshold)
    if status in _FAILURE_STATUSES:
        return _decision(failure, status=status, threshold=threshold, failure_code=status.value)
    if status == RetrievalStatus.NO_RESULTS:
        return _decision(RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE, status=status, threshold=threshold)
    if status != RetrievalStatus.SUCCESS:
        return _decision(failure, status=status, threshold=threshold, failure_code='INVALID_RETRIEVAL_RESULT')
    try:
        assessment = evaluate_evidence(result.results, config=config)
    except InvalidEvidence:
        return _decision(failure, status=status, threshold=threshold, failure_code='INVALID_EVIDENCE')
    except Exception:
        return _decision(failure, status=status, threshold=threshold, failure_code='ROUTING_FAILURE')
    outcome = (RoutingOutcome.TIER_1 if assessment.sufficient
               else RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
    return _decision(outcome, status=status, threshold=threshold, assessment=assessment)


def route_question(question: str, *, provider=None, retrieval_config=None, routing_config=None) -> RoutingDecision:
    """Retrieve once, then route. No answer, citation, message or decision is saved."""
    try:
        config = _config(routing_config)
    except (ValueError, TypeError, OverflowError):
        return _decision(RoutingOutcome.TIER_2_RETRIEVAL_FAILURE, failure_code='ROUTING_CONFIGURATION')
    try:
        result = retrieve(question, provider=provider, config=retrieval_config)
    except Exception:
        # Do not log or expose exceptions, keys, retrieval messages or questions.
        return _decision(RoutingOutcome.TIER_2_RETRIEVAL_FAILURE, threshold=config.min_similarity,
                         failure_code='UNEXPECTED_RETRIEVAL_FAILURE')
    return route_retrieval(result, config=config)
