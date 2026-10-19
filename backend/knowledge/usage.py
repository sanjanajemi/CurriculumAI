"""Live-source Tier 1 assistant citation aggregates; DISTINCT prevents duplicate-citation
inflation.

Belongs to knowledge.
"""
from django.db.models import Count, Q

from chat.models import Message
from .models import KnowledgeSource


def sources_with_usage(queryset=None):
    """Annotate a lazy source queryset with distinct user and conversation counts.

    Only persisted Tier 1 assistant citations from current non-admin owners count,
    including inactive users. Guests have no stored history. Count live source
    links, not snapshots, so deleted sources are never recreated for statistics.
    One aggregate query on evaluation needs no decryption or per-source queries."""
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
