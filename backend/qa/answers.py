"""Dispatch once and recover only allowlisted Tier 1 content/verification failures.

Belongs to qa.
"""
from dataclasses import replace
from django.db import connection

from .fallback import generate_tier2
from .fallback.common import failure
from .generation import GenerationError, generate_tier1
from .routing import FallbackReason, RoutingDecision, RoutingOutcome, TECHNICAL_RECOVERY
from .diagnostics import technical_fallback, fallback_completed


def generate_routed_answer(question, decision, *, tier1_provider=None, tier2_provider=None,
                           user=None, conversation_id=None, context=None,
                           expected_student_message_id=None):
    """Retrieve once; retain strict validation and never retry a failed Tier 2.

    Tier 1 has already unwound its transaction before an eligible error arrives.
    Provider refusals/outages, ownership, encryption and storage errors are excluded.
    Rejected output/evidence is never passed into the general-answer prompt.
    """
    if not isinstance(decision, RoutingDecision):
        return failure('INVALID_ROUTING_DECISION')
    if decision.outcome == RoutingOutcome.TIER_1:
        try:
            return generate_tier1(question, decision, provider=tier1_provider,
                              user=user, conversation_id=conversation_id, context=context,
                              expected_student_message_id=expected_student_message_id)
        except GenerationError as error:
            if connection.needs_rollback:
                return failure('DATABASE_FAILURE')
            if error.code == 'INSUFFICIENT_SUPPORT':
                decision = replace(decision, outcome=RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE,
                               tier=2, fallback_reason=FallbackReason.INSUFFICIENT_EVIDENCE,
                               evidence=(), failure_code=None)
            elif error.code in TECHNICAL_RECOVERY:
                outcome, reason = TECHNICAL_RECOVERY[error.code]
                technical_fallback(error.code)
                decision = replace(decision, outcome=outcome, tier=2, fallback_reason=reason,
                                   evidence=(), failure_code=error.code)
            else:
                return failure(error.code)
    result = generate_tier2(question, decision, provider=tier2_provider,
                           user=user, conversation_id=conversation_id, context=context,
                           expected_student_message_id=expected_student_message_id)
    fallback_completed(result)
    return result
