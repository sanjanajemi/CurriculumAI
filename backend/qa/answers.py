"""Dispatch an existing routing decision; only explicit grounded insufficient-support
changes to Tier 2.

Belongs to qa.
"""
from dataclasses import replace

from .fallback import generate_tier2
from .fallback.common import failure
from .generation import GenerationError, generate_tier1
from .routing import FallbackReason, RoutingDecision, RoutingOutcome


def generate_routed_answer(question, decision, *, tier1_provider=None, tier2_provider=None,
                           user=None, conversation_id=None, context=None,
                           expected_student_message_id=None):
    """Dispatch once; only explicit INSUFFICIENT_SUPPORT changes a Tier 1 attempt to Tier 2.

    Preserve the original fallback reason. Provider, citation and persistence errors
    return a safe failure instead of silently changing response origin."""
    if not isinstance(decision, RoutingDecision):
        return failure('INVALID_ROUTING_DECISION')
    if decision.outcome != RoutingOutcome.TIER_1:
        return generate_tier2(question, decision, provider=tier2_provider,
                              user=user, conversation_id=conversation_id, context=context,
                              expected_student_message_id=expected_student_message_id)
    try:
        return generate_tier1(question, decision, provider=tier1_provider,
                              user=user, conversation_id=conversation_id, context=context,
                              expected_student_message_id=expected_student_message_id)
    except GenerationError as error:
        if error.code == 'INSUFFICIENT_SUPPORT':
            # Retrieval succeeded but the grounded generator found no supported
            # answer. This is evidence insufficiency, not a retrieval outage.
            decision = replace(decision, outcome=RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE,
                               tier=2, fallback_reason=FallbackReason.INSUFFICIENT_EVIDENCE,
                               evidence=(), failure_code=None)
            return generate_tier2(question, decision, provider=tier2_provider,
                                  user=user, conversation_id=conversation_id, context=context,
                                  expected_student_message_id=expected_student_message_id)
        # A generation/access/storage problem is not a retrieval failure. Never
        # invent a fallback reason or turn a failed write into a second answer.
        return failure(error.code)
