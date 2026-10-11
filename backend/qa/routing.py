"""Validate retrieval candidates and select the generation path. The Tier-1 model
decides whole-question sufficiency; technical failure is never weak evidence.

Belongs to qa.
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
    RoutingOutcome.TIER_1: 'Retrieved candidates are ready for whole-question evidence assessment.',
    RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE: 'No usable retrieved course evidence is available.',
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
    """Validated candidate availability, not a semantic support verdict.

    The existing sufficient/qualifying_chunks names describe readiness for the
    Tier-1 assessment call. All valid candidates are retained in retrieval order;
    best_similarity and the legacy threshold remain diagnostic metadata.
    """
    sufficient: bool
    best_similarity: float | None
    candidate_count: int
    qualifying_chunks: tuple[RetrievedChunk, ...]
    threshold: float
    rule_id: str = ROUTING_RULE_ID


@dataclass(frozen=True)
class RoutingDecision:
    """Generation dispatch preserving distinct empty/insufficient/failure reasons.

    TIER_1 dispatches candidates to the joint support-and-answer call; only a
    supported response passing generation validation becomes a Tier-1 answer.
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
    """Validate legacy configuration retained for diagnostics and compatibility.
    """
    config = RoutingConfig.from_settings() if config is None else config
    if not isinstance(config, RoutingConfig):
        raise ValueError('Invalid routing configuration.')
    return config


def evaluate_evidence(chunks, *, config=None) -> EvidenceAssessment:
    """Keep every valid candidate available to the semantic assessment call.

    Inspect ALL scores, not just the first row. Malformed evidence raises a fixed
    domain error, never an insufficient-evidence result. No database/LLM is used.

    Returns:
        EvidenceAssessment with availability, the best score and independently
        copied candidates in the original retrieval order.

    Raises:
        InvalidEvidence: Malformed scores/text/metadata, rather than insufficient
        evidence.
        ValueError: Invalid routing configuration.

    Effects:
        Pure in-memory validation; no database/provider call. Similarity and the
        legacy threshold never decide whether the question is fully answerable.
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
        # Calibration found overlapping supported/unsupported scores. Preserve
        # every candidate so the single Tier-1 call can assess complete coverage.
        qualifying.append(deepcopy(chunk))
    return EvidenceAssessment(bool(qualifying), best, len(chunks), tuple(qualifying), config.min_similarity)


def _decision(outcome, *, status=None, threshold=None, assessment=None, failure_code=None):
    """Construct the dispatch; only the Tier-1 assessment path retains candidates.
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
    """Dispatch validated retrieval candidates without deciding semantic support.

    Returns:
        RoutingDecision selecting Tier-1 assessment or a distinct fallback reason.

    Effects:
        No database, provider or persistence work. Only SUCCESS candidates undergo
        candidate validation; failed retrieval cannot be labelled weak evidence.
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
