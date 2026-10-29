"""QA HTTP adapter for input/access checks and safe structured RAG answers.

Retrieval, routing, generation, citations and encrypted persistence remain in
qa.multiturn. Plaintext history and provider exceptions are never logged here.
"""
import io
import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import APIException
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from .api_schema import ANSWER_SCHEMA
from drf_spectacular.utils import extend_schema_view

from chat.selectors import conversations_for_user
from .api_config import MAX_ANSWER_REQUEST_BYTES
from .diagnostics import answer_diagnostics
from .fallback.common import FRIENDLY_ERROR, FallbackResult, FallbackStatus
from .multiturn import answer_question
from .permissions import IsGuestOrStudent
from .serializers import AnswerRequestSerializer, answer_response
from .throttles import GuestAnswerThrottle, StudentAnswerThrottle

logger = logging.getLogger(__name__)


class AnswerUnavailable(APIException):
    """Fixed friendly infrastructure error, including when DEBUG is enabled."""
    status_code = 503
    default_detail = FRIENDLY_ERROR
    default_code = 'answer_unavailable'


class AnswerRequestTooLarge(APIException):
    """Reject oversized JSON before decoding unbounded guest history."""
    status_code = 413
    default_detail = 'Question request is too large.'
    default_code = 'request_too_large'


class BoundedAnswerJSONParser(JSONParser):
    """Bound actual body bytes rather than trusting Content-Length."""
    def parse(self, stream, media_type=None, parser_context=None):
        """Enforce the QA request-size ceiling before decoding JSON."""
        body = stream.read(MAX_ANSWER_REQUEST_BYTES + 1)
        if len(body) > MAX_ANSWER_REQUEST_BYTES:
            raise AnswerRequestTooLarge()
        return super().parse(io.BytesIO(body), media_type, parser_context)


@method_decorator(never_cache, name='dispatch')
@method_decorator(sensitive_post_parameters('question', 'guest_history'), name='dispatch')
@extend_schema_view(post=ANSWER_SCHEMA)
class AnswerView(APIView):
    """Guest/student answers with owner checks, CSRF and separate request budgets."""
    permission_classes = [IsGuestOrStudent]
    parser_classes = [BoundedAnswerJSONParser]
    renderer_classes = [JSONRenderer]
    throttle_classes = [GuestAnswerThrottle, StudentAnswerThrottle]

    def initial(self, request, *args, **kwargs):
        """Require CSRF for guests too because anonymous session auth skips that check."""
        SessionAuthentication().enforce_csrf(request)
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        """Preserve expected request/access errors; redact unexpected failure details."""
        if not isinstance(exc, (APIException, Http404, DjangoPermissionDenied)):
            logger.warning('Unexpected QA service failure; returning a safe response.')
            exc = AnswerUnavailable()
        return super().handle_exception(exc)

    def post(self, request):
        """Delegate once to RAG and return only safe fields.

        Students get encrypted persistence through the existing service; guests
        remain in memory. Failed student turn IDs support retries without duplicates.
        """
        serializer = AnswerRequestSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        user = request.user if request.user.is_authenticated else None
        if user is not None:
            # Foreign and absent conversation UUIDs have the same response.
            get_object_or_404(conversations_for_user(user), pk=values['conversation_id'])
        with answer_diagnostics() as diagnostic:
            response = answer_question(user=user, **values)
            diagnostic.report(response.result)
        result = response.result
        if isinstance(result, FallbackResult) and result.status == FallbackStatus.FAILURE:
            if result.error_code == 'ACCESS_DENIED':
                raise Http404
            configuration = result.error_code in ('CONFIGURATION', 'CONTEXT_CONFIGURATION')
            return Response({
                'detail': FRIENDLY_ERROR,
                'code': 'configuration_error' if configuration else 'answer_unavailable',
                'answer': None, 'tier': None, 'fallback_reason': result.fallback_reason,
                'citations': [], 'student_message_id': response.student_message_id,
            }, status=409 if result.error_code == 'STALE_CONVERSATION' else 503)
        return Response(answer_response(response))
