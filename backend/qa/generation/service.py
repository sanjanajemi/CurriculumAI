"""Tier 1 freshness checks, grounded generation and atomic encrypted answer/citation
persistence.

Belongs to qa.
"""
from dataclasses import replace
from uuid import UUID

from django.db import DatabaseError, transaction
from django.http import Http404

from chat.encryption import ChatEncryptionError, message_content
from chat.models import Citation, Message
from chat.services import (ChatAccessDenied, _locked_student, _owned_conversation,
                           append_assistant_message)
from knowledge.chunking import _metadata_url
from knowledge.models import KnowledgeSource
from ..generation_config import MAX_EVIDENCE_CHUNKS
from ..retrieval import RetrievalStatus, _eligible_chunks
from ..routing import RoutingDecision, RoutingOutcome, evaluate_evidence
from ..routing_config import RoutingConfig
from .common import CitationSnapshot, GenerationError, GenerationResult
from .openai_provider import OpenAITier1Provider
from .prompts import build_prompt, validate_response


def _evidence(decision):
    """Revalidate all assessment candidates, IDs, scores and uniqueness.

    evaluate_evidence validates availability without filtering by the retained
    threshold. Low-scoring candidates must survive this second validation too.
    """
    if (not isinstance(decision, RoutingDecision) or decision.outcome != RoutingOutcome.TIER_1
            or decision.tier != 1 or decision.fallback_reason is not None
            or decision.retrieval_status != RetrievalStatus.SUCCESS):
        raise GenerationError('NOT_TIER_1')
    try:
        evidence = evaluate_evidence(decision.evidence,
                                     config=RoutingConfig(decision.threshold)).qualifying_chunks
        if not evidence or len(evidence) != len(decision.evidence):
            raise ValueError
        if len(evidence) > MAX_EVIDENCE_CHUNKS:
            raise GenerationError('CONTEXT_LIMIT')
        if (any(type(c.chunk_id) is not int or c.chunk_id <= 0
                or not isinstance(c.source_id, UUID) for c in evidence)
                or len({c.chunk_id for c in evidence}) != len(evidence)):
            raise ValueError
        return evidence  # evaluate_evidence creates independent deep copies.
    except GenerationError:
        raise
    except Exception:
        raise GenerationError('INVALID_EVIDENCE') from None


def _load_evidence(evidence, *, lock=False):
    """Reject changed/deleted/unindexed evidence, including changes during the call."""
    if lock:
        # Source first matches ingestion/deletion lock order. Deterministic order
        # avoids deadlocks for answers citing several overlapping source sets.
        list(KnowledgeSource.objects.filter(pk__in={c.source_id for c in evidence})
             .order_by('pk').select_for_update())
    query = _eligible_chunks().filter(pk__in=[c.chunk_id for c in evidence])
    if lock:
        query = query.select_for_update(of=('self',))
    rows = {row.pk: row for row in query.select_related('source').defer('embedding').order_by('pk')}
    snapshots = []
    for position, item in enumerate(evidence, 1):
        row = rows.get(item.chunk_id)
        if row is None or (row.source_id, row.chunk_index, row.text, row.page_number,
                           row.slide_number, row.locator, row.metadata, row.source.title,
                           row.source.source_type) != (
                item.source_id, item.chunk_index, item.text, item.page_number,
                item.slide_number, item.locator, item.metadata, item.source_title, item.source_type):
            raise GenerationError('STALE_EVIDENCE')
        source = row.source
        snapshots.append(CitationSnapshot(
            marker=f'[S{position}]', position=position, chunk_id=row.pk,
            source_identifier_snapshot=source.pk, source_title_snapshot=source.title,
            source_type_snapshot=source.source_type,
            original_filename_snapshot=source.original_filename.replace('\\', '/').rsplit('/', 1)[-1],
            source_url_snapshot=_metadata_url(source.source_url),
            page_number_snapshot=row.page_number, slide_number_snapshot=row.slide_number,
            locator_snapshot=row.locator,
        ))
    return tuple(snapshots)


def _latest_question(user, conversation_id, question, *, lock=False):
    """Require the owned conversation's latest unanswered student text to match the current
    question, optionally under write locks.
    """
    if lock:
        user = _locked_student(user)
    conversation = _owned_conversation(user, conversation_id, lock=lock)
    latest = conversation.messages.select_related('conversation').order_by('-sequence').first()
    if latest is None or latest.role != Message.Role.STUDENT or message_content(latest) != question:
        raise GenerationError('STALE_CONVERSATION')
    return latest.pk


def generate_tier1(question, decision, *, provider=None, user=None, conversation_id=None,
                   context=None, expected_student_message_id=None):
    """Assess complete evidence support and generate in one call; never attempt Tier 2.
    
    Guests receive an in-memory result. Authenticated students must first append
    the question with the existing chat service to their own conversation. Only
    that unanswered latest turn is inspected. Optional bounded server context is
    supplied separately from evidence; it never contributes citations.
    No transaction or row lock is held across the network request.

    Args:
        question: Current student question, separate from reference history.
        decision: Tier-1 assessment route containing actual retrieved candidates.
        provider: Optional adapter; production uses the OpenAI adapter.
        user, conversation_id: Owner context for encrypted persistence, omitted
            for an in-memory guest answer.
        context: Bounded ContextWindow; it is never citation evidence.
        expected_student_message_id: Retry anchor checked around generation.
    
    Returns:
        GenerationResult with validated citations and, for students, the saved
        message ID.
    
    Raises:
        GenerationError with safe codes for evidence, provider, citation, access,
        conversation freshness, encryption or persistence failure.
    
    Database:
        Final answer and citations commit together.
        Student/conversation/source/chunk
        freshness is rechecked after the network call; no row lock spans that call.
        Guest answers/citations are returned in memory without chat persistence.
    """
    try:
        evidence = _evidence(decision)
        prompt = build_prompt(question, evidence, context=context)
        authenticated = user is not None and user.is_authenticated
        if authenticated and conversation_id is None:
            raise GenerationError('INVALID_CHAT_CONTEXT')
        if not authenticated and conversation_id is not None:
            raise GenerationError('ACCESS_DENIED')
        with transaction.atomic():
            turn_id = (_latest_question(user, conversation_id, question)
                       if authenticated else None)
            if expected_student_message_id is not None and turn_id != expected_student_message_id:
                raise GenerationError('STALE_CONVERSATION')
            snapshots = _load_evidence(evidence)
        provider = OpenAITier1Provider() if provider is None else provider
        try:
            payload = provider.generate(prompt)
        except GenerationError:
            raise
        except Exception:
            raise GenerationError('PROVIDER_FAILURE') from None
        answer, positions = validate_response(payload, evidence)
        citations = tuple(snapshots[i - 1] for i in positions)
        result = GenerationResult(answer=answer, citations=citations)
        try:
            with transaction.atomic():
                # Account -> conversation -> sources -> chunks; all locks are
                # held only during final validation and the atomic write.
                if authenticated and _latest_question(user, conversation_id, question, lock=True) != turn_id:
                    raise GenerationError('STALE_CONVERSATION')
                if _load_evidence(evidence, lock=True) != snapshots:
                    raise GenerationError('STALE_EVIDENCE')
                if authenticated:
                    message = append_assistant_message(user, conversation_id, answer, tier=Message.Tier.TIER_1)
                    Citation.objects.bulk_create([
                        Citation(message=message, source_id=c.source_identifier_snapshot,
                                 chunk_id=c.chunk_id, **c.record_fields()) for c in citations
                    ])
                    result = replace(result, assistant_message_id=message.pk)
            return result
        except DatabaseError:
            raise GenerationError('STORAGE_FAILURE') from None
    except GenerationError:
        raise
    except (ChatAccessDenied, Http404):
        raise GenerationError('ACCESS_DENIED') from None
    except ChatEncryptionError:
        raise GenerationError('ENCRYPTION_FAILURE') from None
    except DatabaseError:
        raise GenerationError('DATABASE_FAILURE') from None
    except Exception:
        raise GenerationError('GENERATION_FAILURE') from None
