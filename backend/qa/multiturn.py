"""Backend answer orchestration: prepare one student turn, retrieve, route and persist at
most one assistant reply.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass

from django.db import DatabaseError, transaction
from django.http import Http404

from chat.encryption import ChatEncryptionError, message_content
from chat.models import Message
from chat.services import (ChatAccessDenied, _locked_student, _owned_conversation,
                           append_student_message)
from knowledge.embeddings import EmbeddingError
from knowledge.embeddings.common import validate_text
from .answers import generate_routed_answer
from .context import (ContextError, context_configuration, guest_context,
                      retrieval_query, stored_context)
from .fallback.common import FallbackResult, failure
from .generation.common import GenerationError, GenerationResult
from .routing import route_question


@dataclass(frozen=True)
class ConversationAnswer:
    """Multi-turn orchestration result and retry/context metadata.

    A student turn ID supports retrying an unanswered turn without duplicate
    persistence.
    """
    result: GenerationResult | FallbackResult
    student_message_id: int | None = None
    context_message_count: int = 0
    context_character_count: int = 0
    retrieval_context_used: bool = False


def _prepare_student_turn(user, conversation_id, question, student_message_id, config):
    """Lock the student/conversation, reuse only the unanswered matching latest turn and
    load prior bounded owner context.
    """
    with transaction.atomic():
        student = _locked_student(user)
        conversation = _owned_conversation(student, conversation_id, lock=True)
        latest = conversation.messages.select_related('conversation').order_by('-sequence').first()
        reusable = (latest is not None and latest.role == Message.Role.STUDENT
                    and message_content(latest) == question)
        if student_message_id is not None:
            if type(student_message_id) is not int or not reusable or latest.pk != student_message_id:
                raise GenerationError('STALE_CONVERSATION')
        elif not reusable:
            latest = append_student_message(student, conversation_id, question)
        context = stored_context(student, conversation_id, before_message_id=latest.pk, config=config)
        return latest.pk, context


def answer_question(question, *, user=None, conversation_id=None, student_message_id=None,
                    guest_history=None, embedding_provider=None, tier1_provider=None,
                    tier2_provider=None, context_config=None, retrieval_config=None,
                    routing_config=None):
    """Persist one student turn, retrieve, route and generate one encrypted answer.

    Retry an unanswered turn using the returned student_message_id. A completed
    turn ID is rejected without another provider call. An identical question after
    an answer is a new turn when no ID is supplied. Network calls hold no locks.

    Args:
        question: Current question, kept first/verbatim in retrieval input.
        user, conversation_id: Owner context, omitted for guests.
        student_message_id: Optional unanswered student turn being retried.
        guest_history: Prior role/content pairs, never accepted for students.
        embedding_provider, tier1_provider, tier2_provider: Injectable adapters;
            tests mock external work and production uses backend providers.
        context_config, retrieval_config, routing_config: Optional typed overrides
            of the centrally configured provisional parameters.

    Returns:
        ConversationAnswer containing the generated result and retry/context
        metadata.

    Database:
        Students get one encrypted user turn and, on success, one encrypted
        assistant
        turn plus Tier 1 citations. Failure may leave an unanswered student turn for
        retry.
        Guests use only in-memory history. Provider calls hold no database row
        locks.

    Security:
        Owner checks precede decryption. Current question remains the main query;
        prior assistant content is reference context, never course evidence.
        The QA HTTP adapter validates input and delegates orchestration here.
    """
    turn_id = None
    try:
        try:
            validate_text(question)
        except EmbeddingError:
            raise GenerationError('INVALID_QUESTION') from None
        config = context_configuration(context_config)
        authenticated = user is not None and user.is_authenticated
        if authenticated:
            if conversation_id is None:
                raise GenerationError('INVALID_CHAT_CONTEXT')
            if guest_history is not None:
                raise ContextError()
            turn_id, context = _prepare_student_turn(user, conversation_id, question, student_message_id, config)
        else:
            if conversation_id is not None or student_message_id is not None:
                raise GenerationError('ACCESS_DENIED')
            context = guest_context(guest_history, config=config)
        query = retrieval_query(question, context)
        decision = route_question(query, provider=embedding_provider,
                                  retrieval_config=retrieval_config, routing_config=routing_config)
        result = generate_routed_answer(
            question, decision, tier1_provider=tier1_provider, tier2_provider=tier2_provider,
            user=user, conversation_id=conversation_id, context=context,
            expected_student_message_id=turn_id,
        )
        return ConversationAnswer(result, turn_id, len(context.turns), context.character_count, query != question)
    except (ContextError, GenerationError) as error:
        result = failure(error.code)
    except (ChatAccessDenied, Http404):
        result = failure('ACCESS_DENIED')
    except ChatEncryptionError:
        result = failure('ENCRYPTION_FAILURE')
    except DatabaseError:
        result = failure('DATABASE_FAILURE')
    except Exception:
        result = failure('GENERATION_FAILURE')
    return ConversationAnswer(result, turn_id)
