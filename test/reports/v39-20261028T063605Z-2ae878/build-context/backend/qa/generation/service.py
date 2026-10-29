"""Tier 1 freshness checks, grounded generation and atomic encrypted answer/citation
persistence.

Belongs to qa.
"""
from dataclasses import replace
from ..diagnostics import capture_error, citation_regeneration, stage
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
from .common import CitationQuoteMismatch, CitationSnapshot, GenerationError, GenerationResult
from .openai_provider import OpenAITier1Provider
from .prompts import build_prompt, validate_response


# Only the recovery prompt changes; question, evidence, context and schema stay identical.
_QUOTE_REGENERATION_INSTRUCTIONS = '''
Regenerate the complete structured response. A previous attempt failed the exact
citation-quotation check. Copy every citation quote directly as one exact,
contiguous substring of its corresponding supplied evidence passage. Preserve
whitespace and punctuation; do not paraphrase, reconstruct or join separated text.
Keep one citation entry per unique used marker and obey all original grounding,
whole-question support and response-format requirements.'''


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
    """Assess whole-question support; regenerate once only for an exact-quote mismatch.

    Args:
        question: Current question, kept separate from conversation context.
        decision: Tier 1 RoutingDecision whose evidence is the only citation material.
        provider: Optional JSON-generation adapter; defaults to OpenAI.
        user: Session student, or None for a non-persistent guest answer.
        conversation_id: Owned conversation with the latest unanswered question;
            required for an authenticated caller and disallowed for guests.
        context: Optional bounded ContextWindow used for interpretation, not evidence.
        expected_student_message_id: Optional turn ID to recheck across the network wait.

    Returns:
        GenerationResult with validated citation snapshots and, for students, the
        encrypted assistant message ID. Guests receive an in-memory result only.

    Raises:
        GenerationError: Rejected support, stale evidence/turn, denied access,
            provider, response, citation, encryption or database failure. Only
            INSUFFICIENT_SUPPORT permits evidence-based fallback; the dispatcher
            separately allowlists citation/response rejection and STALE_EVIDENCE
            for technical recovery after this service unwinds its transaction.

    No row lock spans the provider request. Final freshness checks, encrypted
    message creation and citation writes share a transaction to prevent partial
    assistant answers.
    """
    try:
        stage('EVIDENCE_PREPARATION', tier='TIER_1')
        evidence = _evidence(decision)
        stage('PROMPT_PREPARATION')
        prompt = build_prompt(question, evidence, context=context)
        authenticated = user is not None and user.is_authenticated
        if authenticated and conversation_id is None:
            raise GenerationError('INVALID_CHAT_CONTEXT')
        if not authenticated and conversation_id is not None:
            raise GenerationError('ACCESS_DENIED')
        with transaction.atomic():
            stage('CONVERSATION_EVIDENCE_CHECK')
            turn_id = (_latest_question(user, conversation_id, question)
                       if authenticated else None)
            if expected_student_message_id is not None and turn_id != expected_student_message_id:
                raise GenerationError('STALE_CONVERSATION')
            snapshots = _load_evidence(evidence)
        stage('PROVIDER_CONFIGURATION')
        provider = OpenAITier1Provider() if provider is None else provider
        quote_error = None
        for attempt in range(2):
            try:
                stage('PROVIDER_REQUEST')
                payload = provider.generate(prompt)
            except GenerationError as error:
                if attempt and error.code == 'INVALID_RESPONSE':
                    # Malformed repair output still belongs to citation recovery;
                    # provider outages and safety refusals retain their own codes.
                    raise quote_error from None
                raise
            except Exception:
                raise GenerationError('PROVIDER_FAILURE') from None
            try:
                stage('RESPONSE_STRUCTURE')
                answer, positions = validate_response(payload, evidence)
                break
            except CitationQuoteMismatch as error:
                if attempt:
                    raise
                quote_error = error
                # Check freshness before spending on regeneration; no locks span
                # either provider call, and nothing from the rejected answer is saved.
                stage('REGENERATION_ELIGIBILITY_CHECK')
                with transaction.atomic():
                    if authenticated and _latest_question(user, conversation_id, question) != turn_id:
                        raise GenerationError('STALE_CONVERSATION')
                    if _load_evidence(evidence) != snapshots:
                        raise GenerationError('STALE_EVIDENCE')
                prompt = replace(prompt, instructions=prompt.instructions + _QUOTE_REGENERATION_INSTRUCTIONS)
                citation_regeneration()
            except GenerationError as error:
                if attempt and error.code in {'INSUFFICIENT_SUPPORT', 'INVALID_RESPONSE', 'EMPTY_ANSWER', 'INVALID_CITATION'}:
                    # Retain the original citation-recovery reason rather than
                    # pretending the initial evidence was insufficient.
                    raise quote_error from None
                raise
        citations = tuple(snapshots[i - 1] for i in positions)
        result = GenerationResult(answer=answer, citations=citations)
        try:
            with transaction.atomic():
                stage('FINAL_ELIGIBILITY_CHECK')
                # Account -> conversation -> sources -> chunks; all locks are
                # held only during final validation and the atomic write.
                if authenticated and _latest_question(user, conversation_id, question, lock=True) != turn_id:
                    raise GenerationError('STALE_CONVERSATION')
                if _load_evidence(evidence, lock=True) != snapshots:
                    raise GenerationError('STALE_EVIDENCE')
                if authenticated:
                    stage('ASSISTANT_PERSISTENCE', persistence=True)
                    message = append_assistant_message(user, conversation_id, answer, tier=Message.Tier.TIER_1)
                    Citation.objects.bulk_create([
                        Citation(message=message, source_id=c.source_identifier_snapshot,
                                 chunk_id=c.chunk_id, **c.record_fields()) for c in citations
                    ])
                    result = replace(result, assistant_message_id=message.pk)
            if attempt:
                citation_regeneration(succeeded=True)
            return result
        except DatabaseError:
            raise GenerationError('STORAGE_FAILURE') from None
    except GenerationError as error:
        capture_error(error.code)
        raise
    except (ChatAccessDenied, Http404):
        raise GenerationError('ACCESS_DENIED') from None
    except ChatEncryptionError:
        raise GenerationError('ENCRYPTION_FAILURE') from None
    except DatabaseError:
        raise GenerationError('DATABASE_FAILURE') from None
    except Exception:
        raise GenerationError('GENERATION_FAILURE') from None
