"""Safe JSON responses for unexpected infrastructure failures across all APIs.

Django converts middleware failures into 500 responses before outer middleware
receives them. Protect these APIs even when development DEBUG is enabled.
"""
import logging

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import Http404, JsonResponse
from django.utils.cache import add_never_cache_headers

from accounts.views import AccountUnavailable
from qa.fallback.common import FRIENDLY_ERROR

logger = logging.getLogger(__name__)


class ApiFailureResponseMiddleware:
    """Redact unexpected 500 responses while preserving controlled API errors."""
    def __init__(self, get_response):
        """Retain the inner middleware chain for response inspection."""
        self.get_response = get_response

    def __call__(self, request):
        """Preserve expected responses; redact unexpected API exceptions or Django 500s.

        Django normally converts inner middleware exceptions into responses first.
        The exception branch also covers failures propagating directly to this boundary.
        Exception values and request bodies are never included in this layer's logs.
        """
        try:
            response = self.get_response(request)
        except (Http404, PermissionDenied, SuspiciousOperation):
            # Django retains its normal handling of expected HTTP/security errors.
            raise
        except Exception as exc:
            if not request.path.startswith('/api/'):
                raise
            logger.error('Unexpected API infrastructure exception (%s); returning a safe response.',
                         type(exc).__name__)
            return self._safe_response(request)
        if request.path.startswith('/api/') and response.status_code == 500:
            # Django's normal error logging remains intact; clients receive no debug HTML.
            logger.warning('Unexpected API infrastructure failure; returning a safe response.')
            return self._safe_response(request, original=response)
        return response

    def _safe_response(self, request, *, original=None):
        """Return the established detail-only 503 shape, preserving safe transport headers.

        The outer boundary must not discard CORS/security headers already attached by
        inner middleware. HTML entity headers and diagnostic details are not copied.
        """
        if request.path.startswith('/api/auth/'):
            detail = AccountUnavailable.default_detail
        elif request.path.startswith('/api/qa/'):
            detail = FRIENDLY_ERROR
        else:
            detail = 'An unexpected error occurred. Please try again shortly.'
        response = JsonResponse({'detail': detail}, status=503)
        if original is not None:
            safe_headers = {'vary', 'x-frame-options', 'x-content-type-options',
                            'referrer-policy', 'strict-transport-security',
                            'cross-origin-opener-policy'}
            for name, value in original.items():
                if name.lower() in safe_headers or name.lower().startswith('access-control-'):
                    response[name] = value
        add_never_cache_headers(response)
        return response
