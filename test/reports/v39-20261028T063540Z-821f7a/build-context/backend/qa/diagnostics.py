"""Request-local QA failure diagnostics without student, evidence or provider content.

Services mark fixed processing stages; the HTTP boundary emits a JSON failure
or citation-recovery record. ContextVar isolation prevents cross-request state sharing.
Nothing is persisted in PostgreSQL or exposed through the public API.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import logging
from uuid import uuid4


logger = logging.getLogger(__name__)
_current = ContextVar('qa_failure_diagnostic', default=None)
_CODES = frozenset({
    'INVALID_QUESTION', 'INVALID_ROUTING_DECISION', 'CONFIGURATION', 'PROVIDER_FAILURE',
    'PROVIDER_REFUSAL', 'INVALID_RESPONSE', 'EMPTY_ANSWER', 'INVALID_CITATION',
    'INVALID_CHAT_CONTEXT', 'ACCESS_DENIED', 'STALE_CONVERSATION', 'STALE_EVIDENCE',
    'ENCRYPTION_FAILURE', 'DATABASE_FAILURE', 'STORAGE_FAILURE', 'GENERATION_FAILURE',
    'INVALID_CONTEXT', 'CONTEXT_CONFIGURATION', 'CONTEXT_LIMIT', 'INVALID_EVIDENCE',
    'NOT_TIER_1', 'INSUFFICIENT_SUPPORT',
})


@dataclass
class AnswerDiagnostic:
    """Only fixed codes, counts and booleans: no conversation/account identifiers."""
    request_id: str = field(default_factory=lambda: uuid4().hex)
    stage: str = 'PREPARATION'
    attempted_tier: str | None = None
    retrieval_status: str | None = None
    retrieval_completed: bool = False
    response_validation_failed: bool = False
    persistence_involved: bool = False
    context_message_count: int = 0
    retrieval_context_used: bool = False
    retry_requested: bool = False
    citation_regeneration_attempted: bool = False
    citation_regeneration_succeeded: bool = False
    error_code: str | None = None
    model_id: str | None = None
    tier_1_model_id: str | None = None
    tier_2_model_id: str | None = None
    technical_fallback_initiated: bool = False
    tier_1_failure_code: str | None = None
    tier_1_failure_stage: str | None = None
    fallback_reason: str | None = None
    fallback_category: str | None = None
    tier_2_status: str | None = None

    def report(self, result):
        """Log failures and recovered citation attempts without response content."""
        code = getattr(result, 'error_code', None)
        if not code and not self.citation_regeneration_attempted and not self.model_id and not self.fallback_reason:
            return
        if code:
            capture_error(code)
        event = ('qa_answer_failure' if code else 'qa_technical_fallback' if self.technical_fallback_initiated
                 else 'qa_citation_regeneration' if self.citation_regeneration_attempted else 'qa_answer_complete')
        outcome = ('CONTROLLED_ERROR' if code else 'TECHNICAL_FALLBACK_SUCCESS' if self.technical_fallback_initiated
                   else 'RETRIEVAL_FALLBACK_SUCCESS' if self.fallback_reason == 'RETRIEVAL_FAILURE'
                   else 'EVIDENCE_FALLBACK_SUCCESS' if self.fallback_reason else 'TIER_1_SUCCESS')
        log = logger.warning if code or self.citation_regeneration_attempted or self.technical_fallback_initiated else logger.info
        log(json.dumps({'event': event, 'outcome': outcome, **vars(self)}, sort_keys=True))


def technical_fallback(code):
    """Retain the rejected tier's fixed category/stage without confusing it with a later failure."""
    from .routing import TECHNICAL_RECOVERY
    trace = _current.get()
    if trace is not None and code in TECHNICAL_RECOVERY:
        trace.technical_fallback_initiated = True
        trace.tier_1_failure_code = code
        trace.tier_1_failure_stage = trace.stage
        trace.error_code = None


def fallback_metadata(reason):
    """Classify a validated fallback decision; never infer insufficiency from a technical error."""
    from .routing import FallbackReason, TECHNICAL_RECOVERY
    trace = _current.get()
    if trace is not None and isinstance(reason, FallbackReason):
        trace.fallback_reason = reason.value
        trace.fallback_category = ('TECHNICAL_RECOVERY' if reason in {r for _, r in TECHNICAL_RECOVERY.values()}
                                   else 'RETRIEVAL_FAILURE' if reason == FallbackReason.RETRIEVAL_FAILURE else 'EVIDENCE_BASED')
        if trace.error_code == 'INSUFFICIENT_SUPPORT':
            trace.error_code = None


def fallback_completed(result):
    """Track final external-generation success/failure separately from the original Tier 1 rejection."""
    trace = _current.get()
    if trace is not None:
        trace.tier_2_status = 'FAILURE' if result.error_code else 'SUCCESS'


def generation_model_metadata(model_id, tier):
    """Record only a server-approved model identifier for reproducibility, never response content."""
    from .model_selection import APPROVED_IDS
    trace = _current.get()
    if trace is not None and model_id in APPROVED_IDS:
        trace.model_id = model_id
        if tier == 'TIER_1':
            trace.tier_1_model_id = model_id
        elif tier == 'TIER_2':
            trace.tier_2_model_id = model_id


def stage(name, *, tier=None, persistence=False):
    """Mark an internal constant stage; a no-op outside an observed HTTP request."""
    trace = _current.get()
    if trace is not None:
        trace.stage = name
        if tier is not None:
            trace.attempted_tier = tier
        trace.persistence_involved |= persistence


def capture_error(code):
    """Retain controlled codes only, never exception strings or arbitrary provider values."""
    trace = _current.get()
    if trace is not None:
        # Preserve a precise inner code when a public boundary deliberately redacts it.
        if trace.error_code is None or code != 'GENERATION_FAILURE':
            trace.error_code = code if isinstance(code, str) and code in _CODES else 'GENERATION_FAILURE'
        trace.response_validation_failed = (
            trace.stage.startswith('RESPONSE_') or trace.stage.startswith('CITATION_')
        ) and code != 'INSUFFICIENT_SUPPORT'


def context_metadata(count, augmented, retry):
    """Record bounded context size and query/retry flags, never the underlying text."""
    trace = _current.get()
    if trace is not None:
        trace.context_message_count = count
        trace.retrieval_context_used = augmented
        trace.retry_requested = retry


def citation_regeneration(*, succeeded=False):
    """Record the single recovery attempt; success means validation and persistence passed."""
    trace = _current.get()
    if trace is not None:
        trace.citation_regeneration_attempted = True
        trace.citation_regeneration_succeeded = succeeded


def retrieval_metadata(status):
    """Record a typed retrieval outcome; distinguish a completed search from failure."""
    from .retrieval import RetrievalStatus
    trace = _current.get()
    if trace is not None and isinstance(status, RetrievalStatus):
        trace.retrieval_status = status.value
        trace.retrieval_completed = status in (RetrievalStatus.SUCCESS, RetrievalStatus.NO_RESULTS)


@contextmanager
def answer_diagnostics():
    """Scope diagnostics to one request and always clear state, including on exceptions."""
    trace = AnswerDiagnostic()
    token = _current.set(trace)
    try:
        yield trace
    except Exception:
        capture_error('GENERATION_FAILURE')
        logger.warning(json.dumps({'event': 'qa_answer_failure', 'outcome': 'CONTROLLED_ERROR', **vars(trace)}, sort_keys=True))
        raise
    finally:
        _current.reset(token)
