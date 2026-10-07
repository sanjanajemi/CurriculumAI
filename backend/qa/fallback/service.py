"""Reason-preserving external generation with encrypted student persistence and in-memory
guest results.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import replace

from django.db import DatabaseError, transaction
from django.http import Http404

from chat.encryption import ChatEncryptionError
from chat.models import Message
from chat.services import ChatAccessDenied, append_assistant_message
from ..generation.common import GenerationError
from ..generation.service import _latest_question
from ..generation_config import TIER_2_LABEL
from ..retrieval import RetrievalStatus
from ..routing import FallbackReason, RoutingDecision, RoutingOutcome
from .common import FallbackResult, FallbackStatus, NOTICES, failure
from .openai_provider import OpenAITier2Provider
from .prompts import build_prompt, validate_response


_ROUTES = {
    RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE: FallbackReason.INSUFFICIENT_EVIDENCE,
    RoutingOutcome.TIER_2_RETRIEVAL_FAILURE: FallbackReason.RETRIEVAL_FAILURE,
    RoutingOutcome.TIER_2_EMPTY_CORPUS: FallbackReason.EMPTY_CORPUS,
}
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
    """Consume a Tier 2 routing decision; return a safe outcome, never an API error.
    
    Guests use no database. Authenticated students must have an owned, unanswered
    question already stored by the chat service. Optional bounded conversational
    context is separate from course evidence. No course content is sent to OpenAI.

    Args:
        question: Current question, not a substituted conversation summary.
        decision: Consistent Tier 2 route preserving the precise fallback reason.
        provider: Optional generation adapter; tests inject a mock.
        user, conversation_id: Optional authenticated owner persistence context.
        context: Bounded recent reference turns; no course evidence is included.
        expected_student_message_id: Optional retry anchor for the unanswered turn.
    
    Returns:
        FallbackResult SUCCESS or a friendly FAILURE with no fabricated answer.
    
    Effects:
        Uses general model knowledge with separate bounded conversational context.
        Guests persist nothing. Student success appends one encrypted Tier 2 message
        with the validated reason and no course Citation records.
    """
    reason = None
    try:
        reason = _reason(decision)
        prompt = build_prompt(question, context=context)
        authenticated = user is not None and user.is_authenticated
        if authenticated and conversation_id is None:
            raise GenerationError('INVALID_CHAT_CONTEXT')
        if not authenticated and conversation_id is not None:
            raise GenerationError('ACCESS_DENIED')
        if authenticated:
            with transaction.atomic():
                turn_id = _latest_question(user, conversation_id, question)
                if expected_student_message_id is not None and turn_id != expected_student_message_id:
                    raise GenerationError('STALE_CONVERSATION')
        provider = OpenAITier2Provider() if provider is None else provider
        try:
            payload = provider.generate(prompt)
        except GenerationError:
            raise
        except Exception:
            raise GenerationError('PROVIDER_FAILURE') from None
        answer = validate_response(payload, reason)
        result = FallbackResult(status=FallbackStatus.SUCCESS, fallback_reason=reason,
                                answer=answer, tier=Message.Tier.TIER_2, label=TIER_2_LABEL,
                                explanation=NOTICES[reason])
        if authenticated:
            try:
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
        return failure(error.code, reason=reason)
    except (ChatAccessDenied, Http404):
        return failure('ACCESS_DENIED', reason=reason)
    except ChatEncryptionError:
        return failure('ENCRYPTION_FAILURE', reason=reason)
    except DatabaseError:
        return failure('DATABASE_FAILURE', reason=reason)
    except Exception:
        return failure('GENERATION_FAILURE', reason=reason)
