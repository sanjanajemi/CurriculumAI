"""Successful authenticated-request activity tracking; records internal metadata without
logging message content.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from django.contrib.auth import get_user_model
from django.utils import timezone


class AuthenticatedActivityMiddleware:
    """Record successful authenticated activity without exposing it to administrators.

    Retaining the previous identity handles logout, which replaces request.user.
    """

    def __init__(self, get_response):
        """Retain Django's next-request handler so activity can be recorded after the
        response succeeds.
        """
        self.get_response = get_response

    def __call__(self, request):
        # Keep the account for logout, which replaces request.user with anonymous.
        """Update internal activity only for successful enabled-account requests, including
        login and logout transitions.
        """
        previous_user = request.user if request.user.is_authenticated else None
        response = self.get_response(request)
        user = request.user if request.user.is_authenticated else previous_user
        if 200 <= response.status_code < 400 and user is not None and user.is_active:
            get_user_model().objects.filter(pk=user.pk, is_active=True).update(
                last_activity_at=timezone.now()
            )
        return response
