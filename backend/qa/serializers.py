"""Strict QA inputs and allowlisted plaintext outputs at the HTTP boundary.

Guest history is temporary context; student history is loaded by owner-aware services.
"""
from rest_framework import serializers

from chat.serializers import StrictInputSerializer
from chat.services import MESSAGE_LIMIT
from knowledge.embedding_config import EMBEDDING_MAX_INPUT_BYTES
from knowledge.embeddings.common import EmbeddingError, validate_text
from .context import ContextError, guest_context
from .context_config import MAX_GUEST_HISTORY_MESSAGES
from .fallback.common import FallbackResult, FallbackStatus
from .generation.common import GenerationResult


class TextField(serializers.CharField):
    """Require JSON strings rather than coercing numbers into student text."""
    def to_internal_value(self, data):
        """Reject non-string input before standard length and blank checks."""
        if not isinstance(data, str):
            raise serializers.ValidationError('Expected text.')
        return super().to_internal_value(data)


class HistoryTurnSerializer(StrictInputSerializer):
    """Accept only user/assistant roles and bounded text, rejecting system-role fields.

    History text remains untrusted; role validation alone does not prevent prompt
    injection. Generation instructions keep history separate from course evidence.
    """
    role = serializers.ChoiceField(choices=('user', 'assistant'))
    content = TextField(max_length=MESSAGE_LIMIT, trim_whitespace=False)


class AnswerRequestSerializer(StrictInputSerializer):
    """Validate question shape and separate student IDs from bounded guest history.

    Ownership is checked by the view/service, not by this serializer. Authenticated
    callers must select a stored conversation; guests cannot submit stored IDs.
    """
    question = TextField(max_length=EMBEDDING_MAX_INPUT_BYTES, trim_whitespace=False)
    conversation_id = serializers.UUIDField(required=False)
    student_message_id = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    guest_history = HistoryTurnSerializer(many=True, required=False, max_length=MAX_GUEST_HISTORY_MESSAGES)

    def validate_question(self, value):
        """Preserve programming text while applying the service's UTF-8 byte budget."""
        try:
            validate_text(value)
        except EmbeddingError:
            raise serializers.ValidationError(
                f'Question must contain text within {EMBEDDING_MAX_INPUT_BYTES} UTF-8 bytes.'
            ) from None
        return value

    def validate(self, data):
        """Separate account history from guest context before any provider call."""
        if self.context['request'].user.is_authenticated:
            if 'conversation_id' not in data:
                raise serializers.ValidationError({'conversation_id': 'An owned conversation is required.'})
            if 'guest_history' in data:
                raise serializers.ValidationError({'guest_history': 'Use stored conversation history.'})
        else:
            if 'conversation_id' in data or 'student_message_id' in data:
                raise serializers.ValidationError('Guests cannot select stored conversations or messages.')
            try:
                guest_context(data.get('guest_history'))
            except ContextError as exc:
                if exc.code == 'CONTEXT_CONFIGURATION':
                    raise
                raise serializers.ValidationError({'guest_history': 'Invalid recent conversation history.'}) from None
        return data


class AnswerCitationSerializer(serializers.Serializer):
    """Expose citation snapshots without vectors, storage paths or internal chunk IDs."""
    marker = serializers.CharField()
    position = serializers.IntegerField()
    source_identifier_snapshot = serializers.UUIDField()
    source_title_snapshot = serializers.CharField()
    source_type_snapshot = serializers.CharField()
    original_filename_snapshot = serializers.CharField()
    source_url_snapshot = serializers.CharField()
    page_number_snapshot = serializers.IntegerField(allow_null=True)
    slide_number_snapshot = serializers.IntegerField(allow_null=True)
    locator_snapshot = serializers.CharField()


def answer_response(response):
    """Serialize a service success using an explicit public field allowlist.

    Message identifiers support history updates/retries and remain null for guests.
    Never serialize whole dataclasses containing internal service state.
    """
    result = response.result
    grounded = isinstance(result, GenerationResult)
    if not grounded and not (isinstance(result, FallbackResult) and result.status == FallbackStatus.SUCCESS):
        raise ValueError('Expected a successful answer result.')
    return {
        'answer': result.answer, 'tier': result.tier,
        'fallback_reason': None if grounded else result.fallback_reason,
        'citations': AnswerCitationSerializer(result.citations, many=True).data if grounded else [],
        'label': result.label, 'notice': '' if grounded else result.explanation,
        'student_message_id': response.student_message_id,
        'assistant_message_id': result.assistant_message_id,
    }
