"""Safe account/QA responses for infrastructure failures outside DRF.

Django converts middleware failures into 500 responses before outer middleware
receives them. Protect these APIs even when development DEBUG is enabled.
"""
import logging

from django.http import JsonResponse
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
        """Replace protected API 500 responses with fixed non-cacheable JSON."""
        response = self.get_response(request)
        if response.status_code == 500:
            detail = None
            if request.path.startswith('/api/auth/'):
                detail = AccountUnavailable.default_detail
            elif request.path.startswith('/api/qa/'):
                detail = FRIENDLY_ERROR
            if detail is not None:
                logger.warning('Unexpected API infrastructure failure; returning a safe response.')
                response = JsonResponse({'detail': detail}, status=503)
                add_never_cache_headers(response)
        return response
