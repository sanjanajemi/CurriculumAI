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
    TIER_1 = 'TIER_1'
    TIER_2_INSUFFICIENT_EVIDENCE = 'TIER_2_INSUFFICIENT_EVIDENCE'
    TIER_2_RETRIEVAL_FAILURE = 'TIER_2_RETRIEVAL_FAILURE'
    TIER_2_EMPTY_CORPUS = 'TIER_2_EMPTY_CORPUS'
    TIER_2_CITATION_VALIDATION_FAILURE = 'TIER_2_CITATION_VALIDATION_FAILURE'
    TIER_2_RESPONSE_VALIDATION_FAILURE = 'TIER_2_RESPONSE_VALIDATION_FAILURE'
    TIER_2_SOURCE_VERIFICATION_FAILURE = 'TIER_2_SOURCE_VERIFICATION_FAILURE'


class FallbackReason(StrEnum):
    INSUFFICIENT_EVIDENCE = 'INSUFFICIENT_EVIDENCE'
    RETRIEVAL_FAILURE = 'RETRIEVAL_FAILURE'
    EMPTY_CORPUS = 'EMPTY_CORPUS'
    CITATION_VALIDATION_FAILURE = 'CITATION_VALIDATION_FAILURE'
    RESPONSE_VALIDATION_FAILURE = 'RESPONSE_VALIDATION_FAILURE'
    SOURCE_VERIFICATION_FAILURE = 'SOURCE_VERIFICATION_FAILURE'


# Technical recovery is distinct from retrieval/evidence insufficiency. Shared by
# dispatch and decision validation so arbitrary errors cannot become fallback.
TECHNICAL_RECOVERY = {
    'INVALID_CITATION': (RoutingOutcome.TIER_2_CITATION_VALIDATION_FAILURE, FallbackReason.CITATION_VALIDATION_FAILURE),
    'INVALID_RESPONSE': (RoutingOutcome.TIER_2_RESPONSE_VALIDATION_FAILURE, FallbackReason.RESPONSE_VALIDATION_FAILURE),
    'EMPTY_ANSWER': (RoutingOutcome.TIER_2_RESPONSE_VALIDATION_FAILURE, FallbackReason.RESPONSE_VALIDATION_FAILURE),
    'STALE_EVIDENCE': (RoutingOutcome.TIER_2_SOURCE_VERIFICATION_FAILURE, FallbackReason.SOURCE_VERIFICATION_FAILURE),
}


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
    """Retrieval candidates violate the routing contract, not evidence sufficiency."""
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
    """Validate candidates without a similarity cutoff or a model call.

    Args:
        chunks: List or tuple of RetrievedChunk candidates in retrieval order.
        config: Optional RoutingConfig; its threshold is diagnostic only.

    Returns:
        EvidenceAssessment with independent candidate copies and diagnostic scores.
        The sufficient flag means candidates exist, not that they answer the question.

    Raises:
        InvalidEvidence: A candidate has invalid text, metadata or inconsistent scores.
        ValueError: The configuration is not a RoutingConfig.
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
    """Map retrieval to Tier 1 assessment or a reason-specific Tier 2 decision.

    Empty, failed and candidate-free retrieval remain distinct. This in-memory
    step does not decide semantic support or persist a routing result."""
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
