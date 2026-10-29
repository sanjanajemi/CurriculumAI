"""Reusable OpenAPI-only contracts and annotation helpers shared across backend apps.

These serializers describe existing JSON; views continue to use their original
validation, permission and service code. Helpers never query the database.
"""
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers


class DetailSerializer(serializers.Serializer):
    """Existing single-detail success/error envelope."""
    detail = serializers.CharField()


class EmptySerializer(serializers.Serializer):
    """An explicitly empty JSON object for existing empty-body operations."""
    pass


CSRF_HEADER = OpenApiParameter(
    'X-CSRFToken', location=OpenApiParameter.HEADER, required=True, type=str,
    default='AUTO', description='Required CSRF token. Swagger replaces AUTO with a fresh token; other clients must supply their own.',
)
PAGE = OpenApiParameter('page', type=int, description='One-based page number; fixed page size is 50.')
VALIDATION_ERROR = OpenApiResponse(
    response={
        'oneOf': [
            {'type': 'object', 'additionalProperties': {'oneOf': [
                {'type': 'string'}, {'type': 'array', 'items': {'oneOf': [
                    {'type': 'string'}, {'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'string'}}},
                ]}},
            ]}},
            {'type': 'array', 'items': {'type': 'string'}},
        ],
    }, description='Existing DRF field errors, non_field_errors, detail or root error list; no new envelope is introduced.',
    examples=[OpenApiExample('Field validation', value={'email': ['Enter a valid email address.']}),
              OpenApiExample('Invalid input', value={'detail': 'Invalid conversation input.'})],
)
ERROR_DESCRIPTIONS = {
    401: 'Invalid email or password; account existence is not disclosed.',
    403: 'Missing session, forbidden role/ownership, or failed CSRF/origin validation.',
    404: 'Not found; foreign conversations are indistinguishable from absent ones.',
    409: 'Operation conflicts with the current source/conversation state.',
    413: 'Request body or uploaded file exceeds the endpoint limit.',
    415: 'Unsupported media type.',
    429: 'Rate limit/cooldown exceeded. Retry-After gives seconds to wait.',
    503: 'Service temporarily unavailable; only a fixed safe detail is returned.',
}
ROLE_DESCRIPTIONS = {
    'public': 'Public: no login required. Mutations still require CSRF.',
    'authenticated': 'Authenticated active account (student or administrator).',
    'student': 'Authenticated active student only. Guests, staff and superusers are denied; conversations must belong to the caller.',
    'administrator': 'Authenticated active administrator/staff only. Students and guests are denied.',
    'guest-or-student': 'Guest or authenticated active student. Administrators and superusers are denied.',
}


def operation(tag, summary, role, *, response=DetailSerializer, status=200, request=None,
              write=False, errors=(), description='', parameters=(), examples=(), responses=None, operation_id=None):
    """Build a method annotation with explicit access, CSRF and existing error contracts."""
    result = {status: OpenApiResponse(response=response)}
    for code in errors:
        result[code] = VALIDATION_ERROR if code == 400 else OpenApiResponse(
            DetailSerializer, description=ERROR_DESCRIPTIONS[code],
        )
    result.update(responses or {})
    documented_parameters = ([CSRF_HEADER] if write else []) + list(parameters)
    if 429 in errors:
        documented_parameters.append(OpenApiParameter(
            'Retry-After', type=int, location=OpenApiParameter.HEADER, response=[429],
            description='Seconds to wait before retrying after throttling or resend cooldown.',
        ))
    kwargs = {}
    if role == 'public':
        kwargs['auth'] = []
    elif role == 'guest-or-student':
        kwargs['auth'] = [{'cookieAuth': []}, {}]
    return extend_schema(
        tags=[tag], summary=summary, description=ROLE_DESCRIPTIONS[role] + '\n\n' + description,
        request=request, responses=result, parameters=documented_parameters,
        examples=list(examples), extensions={'x-access-role': role}, operation_id=operation_id, **kwargs,
    )


def page_serializer(name, item):
    """Describe the existing fifty-row PageNumberPagination envelope without adding pagination."""
    return inline_serializer(name=name, fields={
        'count': serializers.IntegerField(min_value=0),
        'next': serializers.URLField(allow_null=True),
        'previous': serializers.URLField(allow_null=True),
        'results': item(many=True),
    })


def finalize_schema(result, generator, request, public):
    """Apply password widgets and null-only fields after reusable enum extraction.

    The enum hook strips null choices; restore null-only contracts afterwards so
    failed answers cannot appear to contain text or a successful tier.
    """
    for schema in result.get('components', {}).get('schemas', {}).values():
        for name, field in schema.get('properties', {}).items():
            if field.pop('x-always-null', False):
                field['enum'] = [None]
            if 'password' in name and field.get('writeOnly') and field.get('type') == 'string':
                field['format'] = 'password'
    schemas = result.get('components', {}).get('schemas', {})
    # Read-only model choices omit blank in DRF introspection, although queued
    # sources and student messages legitimately return these existing values.
    for component, fields in {
        'KnowledgeSource': ('current_stage', 'failed_stage'),
        'KnowledgeSourceUsage': ('current_stage', 'failed_stage'),
        'Message': ('tier', 'fallback_reason'),
    }.items():
        for name in fields:
            field = schemas.get(component, {}).get('properties', {}).get(name)
            if field and field.get('allOf'):
                field['oneOf'] = field.pop('allOf') + [{'type': 'string', 'enum': ['']}]
    # The documentation distinguishes evidence-bearing answers from outcomes
    # that must never contain course citations; this does not validate live data.
    for component, bounds in {
        'Tier1Answer': {'minItems': 1}, 'Tier2Answer': {'maxItems': 0},
        'AnswerFailure': {'maxItems': 0},
    }.items():
        field = schemas.get(component, {}).get('properties', {}).get('citations')
        if field:
            field.update(bounds)
    # File sources have no website URL; an empty string is part of the existing
    # response rather than an invalid absolute URI or a null value.
    for component in ('KnowledgeSource', 'KnowledgeSourceUsage'):
        field = schemas.get(component, {}).get('properties', {}).get('source_url')
        if field:
            field.pop('type', None)
            field.pop('format', None)
            field['oneOf'] = [{'type': 'string', 'format': 'uri'}, {'type': 'string', 'enum': ['']}]
    return result
