"""Reason-preserving external generation with encrypted student persistence and in-memory
guest results.

Belongs to qa.
"""
from dataclasses import replace
from ..diagnostics import capture_error, stage, fallback_metadata

from django.db import DatabaseError, transaction
from django.http import Http404

from chat.encryption import ChatEncryptionError
from chat.models import Message
from chat.services import ChatAccessDenied, append_assistant_message
from ..generation.common import GenerationError
from ..generation.service import _latest_question
from ..generation_config import TIER_2_LABEL
from ..retrieval import RetrievalStatus
from ..routing import FallbackReason, RoutingDecision, RoutingOutcome, TECHNICAL_RECOVERY
from .common import FallbackResult, FallbackStatus, NOTICES, failure
from .openai_provider import OpenAITier2Provider
from .prompts import build_prompt, validate_response


_ROUTES = {
    RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE: FallbackReason.INSUFFICIENT_EVIDENCE,
    RoutingOutcome.TIER_2_RETRIEVAL_FAILURE: FallbackReason.RETRIEVAL_FAILURE,
    RoutingOutcome.TIER_2_EMPTY_CORPUS: FallbackReason.EMPTY_CORPUS,
}
_ROUTES.update({outcome: reason for outcome, reason in TECHNICAL_RECOVERY.values()})
_EMPTY = {RetrievalStatus.EMPTY_CORPUS, RetrievalStatus.NO_INDEXED_SOURCES,
          RetrievalStatus.NO_SEARCHABLE_CHUNKS}
_SUCCESS = {RetrievalStatus.SUCCESS, RetrievalStatus.NO_RESULTS}
_ROUTING_FAILURES = {'ROUTING_CONFIGURATION', 'INVALID_RETRIEVAL_RESULT',
                     'UNEXPECTED_RETRIEVAL_FAILURE'}


def _reason(decision):
    """Validate consistency between Tier 2 outcome, retrieval status and reason so
    technical failure cannot masquerade as insufficiency.
    """
    if not isinstance(decision, RoutingDecision) or type(decision.tier) is not int or decision.tier != 2:
        raise GenerationError('INVALID_ROUTING_DECISION')
    reason = _ROUTES.get(decision.outcome)
    if reason is None or reason != decision.fallback_reason:
        raise GenerationError('INVALID_ROUTING_DECISION')
    status = decision.retrieval_status
    if reason in {item[1] for item in TECHNICAL_RECOVERY.values()}:
        if (not isinstance(status, RetrievalStatus) or status != RetrievalStatus.SUCCESS or decision.evidence
                or TECHNICAL_RECOVERY.get(decision.failure_code) != (decision.outcome, reason)):
            raise GenerationError('INVALID_ROUTING_DECISION')
        return reason
    if ((reason == FallbackReason.INSUFFICIENT_EVIDENCE and status not in _SUCCESS)
            or (reason == FallbackReason.EMPTY_CORPUS and status not in _EMPTY)
            or (reason == FallbackReason.RETRIEVAL_FAILURE
                and (status in _EMPTY or status == RetrievalStatus.NO_RESULTS
                     or (status == RetrievalStatus.SUCCESS
                         and decision.failure_code not in {'INVALID_EVIDENCE', 'ROUTING_FAILURE'})
                     or (status is None and decision.failure_code not in _ROUTING_FAILURES)))):
        # Invalid scores/contracts can fail routing even after SUCCESS. The router
        # records a failure_code for that case; it must not become insufficiency.
        raise GenerationError('INVALID_ROUTING_DECISION')
    if status is not None and not isinstance(status, RetrievalStatus):
        raise GenerationError('INVALID_ROUTING_DECISION')
    return reason


def generate_tier2(question, decision, *, provider=None, user=None, conversation_id=None,
                   context=None, expected_student_message_id=None) -> FallbackResult:
    """Generate a labelled external answer while preserving the validated fallback reason.

    Args:
        question: Current student question for general-knowledge generation.
        decision: Consistent Tier 2 RoutingDecision retaining the reason for fallback.
        provider: Optional JSON-generation adapter; defaults to OpenAI.
        user: Session student, or None for a non-persistent guest answer.
        conversation_id: Owned conversation with a latest unanswered matching turn;
            required for authenticated callers and disallowed for guests.
        context: Optional bounded history, without a new retrieved evidence array.
        expected_student_message_id: Optional retry anchor checked before generation.

    Returns:
        FallbackResult containing a labelled, citation-free answer or a safe failure.
        The validated fallback reason survives provider and persistence failures.

    History may contain earlier course answers, but their citations must not be
    reused as current evidence. After generation, the turn ID is rechecked before
    atomically appending an encrypted Tier 2 message. Guests persist nothing;
    exceptions become fixed failure codes rather than raw provider/database errors.
    """
    reason = None
    try:
        stage('FALLBACK_PREPARATION', tier='TIER_2')
        reason = _reason(decision)
        fallback_metadata(reason)
        prompt = build_prompt(question, context=context)
        authenticated = user is not None and user.is_authenticated
        if authenticated and conversation_id is None:
            raise GenerationError('INVALID_CHAT_CONTEXT')
        if not authenticated and conversation_id is not None:
            raise GenerationError('ACCESS_DENIED')
        if authenticated:
            stage('CONVERSATION_CHECK')
            with transaction.atomic():
                turn_id = _latest_question(user, conversation_id, question)
                if expected_student_message_id is not None and turn_id != expected_student_message_id:
                    raise GenerationError('STALE_CONVERSATION')
        stage('PROVIDER_CONFIGURATION')
        provider = OpenAITier2Provider() if provider is None else provider
        try:
            stage('PROVIDER_REQUEST')
            payload = provider.generate(prompt)
        except GenerationError:
            raise
        except Exception:
            raise GenerationError('PROVIDER_FAILURE') from None
        stage('RESPONSE_FALLBACK_VALIDATION')
        answer = validate_response(payload, reason)
        result = FallbackResult(status=FallbackStatus.SUCCESS, fallback_reason=reason,
                                answer=answer, tier=Message.Tier.TIER_2, label=TIER_2_LABEL,
                                explanation=NOTICES[reason])
        if authenticated:
            try:
                stage('ASSISTANT_PERSISTENCE', persistence=True)
                with transaction.atomic():
                    if _latest_question(user, conversation_id, question, lock=True) != turn_id:
                        raise GenerationError('STALE_CONVERSATION')
                    message = append_assistant_message(user, conversation_id, answer,
                                                       tier=Message.Tier.TIER_2, fallback_reason=reason.value)
                    result = replace(result, assistant_message_id=message.pk)
            except DatabaseError:
                raise GenerationError('STORAGE_FAILURE') from None
        return result
    except GenerationError as error:
        capture_error(error.code)
        return failure(error.code, reason=reason)
    except (ChatAccessDenied, Http404):
        return failure('ACCESS_DENIED', reason=reason)
    except ChatEncryptionError:
        return failure('ENCRYPTION_FAILURE', reason=reason)
    except DatabaseError:
        return failure('DATABASE_FAILURE', reason=reason)
    except Exception:
        return failure('GENERATION_FAILURE', reason=reason)
