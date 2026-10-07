"""Validated top-k and optional candidate distance cutoff; neither decides evidence
sufficiency.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass
import math

from django.conf import settings

DEFAULT_TOP_K = 5
MAX_TOP_K = 100
DEFAULT_MAX_DISTANCE = None


@dataclass(frozen=True)
class RetrievalConfig:
    """Bounded top-k candidate count and optional cosine-distance cutoff.

    Candidate filtering is separate from the routing evidence-sufficiency threshold.
    """
    top_k: int = DEFAULT_TOP_K
    max_distance: float | None = DEFAULT_MAX_DISTANCE

    def __post_init__(self):
        """Bound top-k and require an optional finite cosine-distance cutoff in the
        mathematical range zero to two.
        """
        if type(self.top_k) is not int or not 1 <= self.top_k <= MAX_TOP_K:
            raise ValueError('Invalid retrieval configuration.')
        if self.max_distance is not None:
            if (type(self.max_distance) not in (int, float)
                    or not math.isfinite(self.max_distance)
                    or not 0 <= self.max_distance <= 2):
                raise ValueError('Invalid retrieval configuration.')

    @classmethod
    def from_settings(cls):
        """Parse central environment values, preserving an empty distance setting as no
        candidate filter.
        """
        top_k = getattr(settings, 'RETRIEVAL_TOP_K', DEFAULT_TOP_K)
        distance = getattr(settings, 'RETRIEVAL_MAX_DISTANCE', DEFAULT_MAX_DISTANCE)
        try:
            if top_k is None:
                top_k = DEFAULT_TOP_K
            if isinstance(top_k, str):
                top_k = int(top_k)
            if isinstance(distance, str):
                distance = float(distance) if distance.strip() else None
            return cls(top_k=top_k, max_distance=distance)
        except (ValueError, TypeError, OverflowError):
            raise ValueError('Invalid retrieval configuration.') from None
