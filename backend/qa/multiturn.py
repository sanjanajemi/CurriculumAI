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
from .diagnostics import capture_error, context_metadata, retrieval_metadata, stage
from .context import (ContextError, context_configuration, guest_context,
                      retrieval_query, stored_context)
from .fallback.common import FallbackResult, failure
from .generation.common import GenerationError, GenerationResult
from .routing import route_question
from .model_selection import begin_generation_request, end_generation_request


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
        stage('STUDENT_TURN_PREPARATION', persistence=True)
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
        stage('CONTEXT_LOADING')
        context = stored_context(student, conversation_id, before_message_id=latest.pk, config=config)
        return latest.pk, context


def answer_question(question, *, user=None, conversation_id=None, student_message_id=None,
                    guest_history=None, embedding_provider=None, tier1_provider=None,
                    tier2_provider=None, context_config=None, retrieval_config=None,
                    routing_config=None):
    """Prepare a question, retrieve once, route and generate with bounded context.

    Args:
        question: Current question, preserved separately from history.
        user: Session user, or None for an in-memory guest request.
        conversation_id: Owned conversation UUID; required for a signed-in student.
        student_message_id: Optional retry anchor matching the latest unanswered
            student turn and question; an answered or changed turn is rejected.
        guest_history: Prior role/content dictionaries, excluding this question;
            accepted only for guests.
        embedding_provider: Optional query-embedding adapter for isolated tests.
        tier1_provider: Optional grounded-generation adapter.
        tier2_provider: Optional external-generation adapter.
        context_config: Optional typed history budgets.
        retrieval_config: Optional typed candidate-search settings.
        routing_config: Optional typed diagnostic routing settings.

    Returns:
        ConversationAnswer containing a success or safe failure, retry anchor and
        context counts. A failed attempt may retain an encrypted student turn.

    Network calls hold no row locks. Registered turns are stored at most once for
    the matching retry anchor; guest history is never persisted. Prior assistant
    text remains context, not course evidence. Exceptions are converted to safe
    failure results rather than exposed to the HTTP caller.
    """
    turn_id = None
    model_token = None
    try:
        context_metadata(0, False, student_message_id is not None)
        stage('QUESTION_VALIDATION')
        try:
            validate_text(question)
        except EmbeddingError:
            raise GenerationError('INVALID_QUESTION') from None
        stage('MODEL_CONFIGURATION')
        model_token = begin_generation_request()
        stage('CONTEXT_CONFIGURATION')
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
            stage('CONTEXT_LOADING')
            context = guest_context(guest_history, config=config)
        stage('RETRIEVAL_QUERY')
        query = retrieval_query(question, context)
        context_metadata(len(context.turns), query != question, student_message_id is not None)
        stage('RETRIEVAL')
        decision = route_question(query, provider=embedding_provider,
                                  retrieval_config=retrieval_config, routing_config=routing_config)
        retrieval_metadata(decision.retrieval_status)
        result = generate_routed_answer(
            question, decision, tier1_provider=tier1_provider, tier2_provider=tier2_provider,
            user=user, conversation_id=conversation_id, context=context,
            expected_student_message_id=turn_id,
        )
        return ConversationAnswer(result, turn_id, len(context.turns), context.character_count, query != question)
    except (ContextError, GenerationError) as error:
        capture_error(error.code)
        result = failure(error.code)
    except (ChatAccessDenied, Http404):
        result = failure('ACCESS_DENIED')
    except ChatEncryptionError:
        result = failure('ENCRYPTION_FAILURE')
    except DatabaseError:
        result = failure('DATABASE_FAILURE')
    except Exception:
        result = failure('GENERATION_FAILURE')
    finally:
        end_generation_request(model_token)
    return ConversationAnswer(result, turn_id)
