"""Cost-control throttles for QA requests, using DRF's configured cache.

LocMemCache is suitable for one development process. Multiple workers need a
shared cache for consistent budgets; these throttles are not a DDoS boundary.
"""
from rest_framework.throttling import SimpleRateThrottle

from .api_config import GUEST_ANSWER_RATE, STUDENT_ANSWER_RATE


class GuestAnswerThrottle(SimpleRateThrottle):
    """Limit anonymous AI requests by IP; forwarded headers follow NUM_PROXIES policy."""
    scope = 'qa_guest_answer'
    rate = GUEST_ANSWER_RATE

    def get_cache_key(self, request, view):
        """Use the client address only for guests; students have a separate account budget."""
        if request.user.is_authenticated:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class StudentAnswerThrottle(SimpleRateThrottle):
    """Limit student AI requests by account so changing IP does not reset the budget."""
    scope = 'qa_student_answer'
    rate = STUDENT_ANSWER_RATE

    def get_cache_key(self, request, view):
        """Select the server-authenticated user identifier without exposing it in output."""
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {'scope': self.scope, 'ident': request.user.pk}
