"""Live-source Tier 1 assistant citation aggregates; DISTINCT prevents duplicate-citation
inflation.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.db.models import Count, Q

from chat.models import Message
from .models import KnowledgeSource


def sources_with_usage(queryset=None):
    """Annotate a source queryset in one query for trusted admin read views.

    Count persisted Tier 1 assistant citations from registered student accounts,
    including inactive accounts. Guests have no stored conversations. Staff and
    superusers are excluded; role flags reflect the current account state.
    Live citation foreign keys are authoritative, never identifier snapshots.

    Returns:
        A lazy source queryset annotated with distinct_user_count and
        conversation_count.

    Database:
        One aggregate SELECT when evaluated; no writes and no per-source count
        query.

    Privacy:
        Count only live-source Tier 1 assistant citations from registered students.
        No user lists, chat content, decryption or activity timestamps are exposed.
    """
    if queryset is None:
        # Aggregate queries discard Meta.ordering; keep list pagination stable.
        queryset = KnowledgeSource.objects.order_by(*KnowledgeSource._meta.ordering)
    # SQL counts distinct owners/conversations rather than fetching chat content.
    # Multiple chunks or repeated answers from one source must not inflate usage.
    used = Q(
        citations__message__role=Message.Role.ASSISTANT,
        citations__message__tier=Message.Tier.TIER_1,
        citations__message__conversation__owner__is_staff=False,
        citations__message__conversation__owner__is_superuser=False,
    )
    return queryset.annotate(
        distinct_user_count=Count('citations__message__conversation__owner_id', filter=used, distinct=True),
        conversation_count=Count('citations__message__conversation_id', filter=used, distinct=True),
    )
