"""Hybrid routing identity and validated legacy similarity metadata.

The retained threshold no longer filters evidence or establishes answerability.

Belongs to qa.
"""
from dataclasses import dataclass
import math

from django.conf import settings

DEFAULT_MIN_SIMILARITY = 0.70
ROUTING_RULE_ID = 'semantic-whole-question-v1'


@dataclass(frozen=True)
class RoutingConfig:
    """Legacy threshold retained for configuration compatibility and diagnostics.

    Changing this value does not change candidate eligibility or semantic routing.
    """
    min_similarity: float = DEFAULT_MIN_SIMILARITY

    def __post_init__(self):
        """Keep legacy configuration valid without using it as an answerability gate.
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
        """Parse the legacy environment value, preserving its documented default.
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
