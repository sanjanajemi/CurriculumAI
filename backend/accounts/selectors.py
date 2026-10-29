"""SQL-derived 90-day activity labels; only email and the label enter the administrator
user list.

Belongs to accounts.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Case, CharField, Value, When
from django.utils import timezone


def students_with_activity_status():
    """Calculate Active/Inactive in SQL from the inclusive 90-day interval without exposing
    the exact timestamp.

    Returns a lazy User queryset ordered by email, excluding staff/superusers but
    including disabled accounts. Its activity_status annotation describes recent
    successful activity, not the is_active permission flag. The serializer exposes
    only email/status; this query neither decrypts nor reads conversations.
    """
    now = timezone.now()
    return get_user_model().objects.filter(is_staff=False, is_superuser=False).annotate(
        activity_status=Case(
            When(last_activity_at__gte=now - timedelta(days=90), last_activity_at__lte=now,
                 then=Value('Active')),
            default=Value('Inactive'), output_field=CharField(),
        )
    ).order_by('email')
