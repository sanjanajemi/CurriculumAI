"""Provisional best-similarity evidence rule; its threshold is an evaluation parameter, not
a truth score.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass
import math

from django.conf import settings

DEFAULT_MIN_SIMILARITY = 0.70
ROUTING_RULE_ID = 'best-similarity-v1'


@dataclass(frozen=True)
class RoutingConfig:
    """Validated provisional minimum cosine similarity for evidence routing.

    This heuristic is calibrated later; similarity is not a factual-support probability.
    """
    min_similarity: float = DEFAULT_MIN_SIMILARITY

    def __post_init__(self):
        """Require a finite provisional similarity threshold between zero and one; this is
        a policy parameter, not a probability.
        """
        try:
            valid = (type(self.min_similarity) in (int, float)
                     and math.isfinite(self.min_similarity)
                     and 0 <= self.min_similarity <= 1)
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError('Invalid routing configuration.')

    @classmethod
    def from_settings(cls):
        """Parse the centrally configured provisional threshold or use the documented
        initial default.
        """
        value = getattr(settings, 'ROUTING_MIN_SIMILARITY', None)
        try:
            if value is None:
                value = DEFAULT_MIN_SIMILARITY
            elif isinstance(value, str):
                value = float(value)
            return cls(min_similarity=value)
        except (ValueError, TypeError, OverflowError):
            raise ValueError('Invalid routing configuration.') from None
