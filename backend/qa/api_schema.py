"""Distinct Tier 1, Tier 2 and safe failure contracts for the existing RAG HTTP adapter.

These documentation-only serializers never generate answers or read stored history.
"""
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, PolymorphicProxySerializer, extend_schema_field
from rest_framework import serializers

from config.schema import DetailSerializer, operation
from .fallback.common import FRIENDLY_ERROR, NOTICES
from .generation_config import TIER_1_LABEL, TIER_2_LABEL
from .serializers import AnswerCitationSerializer, AnswerRequestSerializer
from .routing import FallbackReason

REASONS = tuple(reason.value for reason in FallbackReason)


@extend_schema_field({'type': 'string', 'nullable': True, 'x-always-null': True})
class NullField(serializers.Field):
    """Schema-only always-null field in success/failure response alternatives."""
    pass


class AnswerBaseSerializer(serializers.Serializer):
    """Safe answer envelope; message identifiers are null for guests."""
    answer = serializers.CharField()
    label = serializers.CharField()
    notice = serializers.CharField(allow_blank=True)
    student_message_id = serializers.IntegerField(allow_null=True)
    assistant_message_id = serializers.IntegerField(allow_null=True)


class Tier1AnswerSerializer(AnswerBaseSerializer):
    """Course-grounded answer with validated snapshots of actual retrieved chunks."""
    tier = serializers.ChoiceField(choices=('TIER_1',))
    fallback_reason = NullField()
    citations = AnswerCitationSerializer(many=True, min_length=1)


class Tier2AnswerSerializer(AnswerBaseSerializer):
    """External answer with a distinct fallback reason and no course citations."""
    tier = serializers.ChoiceField(choices=('TIER_2',))
    fallback_reason = serializers.ChoiceField(choices=REASONS)
    citations = AnswerCitationSerializer(many=True, max_length=0)


class AnswerFailureSerializer(serializers.Serializer):
    """Friendly failed turn; no invented answer or provider error is returned."""
    detail = serializers.CharField()
    code = serializers.ChoiceField(choices=('configuration_error', 'answer_unavailable'))
    answer = NullField()
    tier = NullField()
    fallback_reason = serializers.ChoiceField(choices=REASONS, allow_null=True)
    citations = AnswerCitationSerializer(many=True, max_length=0)
    student_message_id = serializers.IntegerField(allow_null=True)


ANSWER = PolymorphicProxySerializer(component_name='Answer', serializers={
    'TIER_1': Tier1AnswerSerializer, 'TIER_2': Tier2AnswerSerializer,
}, resource_type_field_name='tier')
FAILURE = PolymorphicProxySerializer(component_name='AnswerUnavailable',
    serializers=[AnswerFailureSerializer, DetailSerializer], resource_type_field_name=None)
TIER_1_EXAMPLE = {
    'answer': 'Pattern matching checks a value against structured patterns [S1].',
    'tier': 'TIER_1', 'fallback_reason': None, 'label': TIER_1_LABEL, 'notice': '',
    'student_message_id': None, 'assistant_message_id': None,
    'citations': [{'marker': '[S1]', 'position': 1,
        'source_identifier_snapshot': '11111111-1111-4111-8111-111111111111',
        'source_title_snapshot': 'Programming lecture', 'source_type_snapshot': 'PDF',
        'original_filename_snapshot': 'lecture.pdf', 'source_url_snapshot': '',
        'page_number_snapshot': 4, 'slide_number_snapshot': None, 'locator_snapshot': 'Page 4'}],
}
ANSWER_SCHEMA = operation('Question answering', 'Answer a question with bounded multi-turn RAG', 'guest-or-student',
    request=AnswerRequestSerializer, response=ANSWER, write=True,
    errors=(400, 403, 404, 413, 415, 429), responses={
        409: OpenApiResponse(AnswerFailureSerializer, description='Stale or already answered student turn; do not duplicate persistence.'),
        503: OpenApiResponse(FAILURE, description='Missing configuration, provider or internal failure. No raw upstream exception or secret is exposed.'),
    }, description=(
        'Guests send question and optional guest_history (user/assistant turns); nothing is persisted. '
        'Students must send their own conversation_id and cannot supply guest_history. student_message_id '
        'optionally retries a matching unanswered stored turn. The current question stays the main retrieval query. '
        'Recent context is bounded; prior assistant text is never course evidence. Only INDEXED sources are retrieved. '
        'Tier 1 uses retrieved evidence and validated [S1] citation snapshots. Tier 2 is explicitly external with no '
        'course citations: INSUFFICIENT_EVIDENCE means retrieval worked but evidence was inadequate; '
        'RETRIEVAL_FAILURE means course retrieval was unavailable; EMPTY_CORPUS means no usable indexed material. '
        'CITATION_VALIDATION_FAILURE, RESPONSE_VALIDATION_FAILURE and SOURCE_VERIFICATION_FAILURE '
        'identify technical recovery after Tier 1 rejection; they do not imply insufficient evidence. '
        'Exact quotation mismatches retain one Tier 1 repair attempt before recovery. '
        'Permissions, safety refusals, database, encryption and persistence failures do not trigger technical fallback. '
        'Authenticated messages are encrypted at rest and stored once; guests receive null message IDs. '
        'Questions must fit 8191 UTF-8 bytes; request body limit is 128 KiB. Configurable request budgets '
        'default to ten guest requests/minute per IP and twenty student requests/minute per account. '
        'Try it out can use real OpenAI credit. Examples are synthetic, not guaranteed generated answers.'
    ), examples=(
        OpenApiExample('Guest question', request_only=True, value={'question': 'What is pattern matching?'}),
        OpenApiExample('Student follow-up', request_only=True, value={
            'question': 'Explain that more simply.', 'conversation_id': '22222222-2222-4222-8222-222222222222'}),
        OpenApiExample('Tier 1 course evidence', response_only=True, status_codes=['200'], value=TIER_1_EXAMPLE),
        *(OpenApiExample('Tier 2: ' + reason, response_only=True, status_codes=['200'], value={
            'answer': f'{TIER_2_LABEL}\n\n{NOTICES[reason]}\n\nAn external explanation of the programming concept.', 'tier': 'TIER_2',
            'fallback_reason': reason, 'label': TIER_2_LABEL, 'notice': NOTICES[reason], 'citations': [],
            'student_message_id': None, 'assistant_message_id': None,
        }) for reason in REASONS),
        OpenApiExample('Safe generation failure', response_only=True, status_codes=['503'], value={
            'detail': FRIENDLY_ERROR, 'code': 'answer_unavailable', 'answer': None, 'tier': None,
            'fallback_reason': 'RETRIEVAL_FAILURE', 'citations': [], 'student_message_id': None,
        }),
    ))
