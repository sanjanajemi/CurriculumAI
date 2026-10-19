"""Backend answer orchestration: prepare one student turn, retrieve, route and persist at
most one assistant reply.

Belongs to qa.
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
    """Prepare a question, retrieve once, route and generate with bounded context.

    Students supply an owned conversation; student_message_id can reuse only its
    matching latest unanswered turn. A failed attempt may leave that encrypted
    turn for retry. Guests supply guest_history instead and persist no chat data.

    Return ConversationAnswer with the result, retry anchor and context counts.
    Provider/config overrides support isolated tests. Network calls hold no row
    locks, and prior assistant text is context only, never course evidence.
    Rejected access, context or infrastructure becomes a safe failure result."""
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
