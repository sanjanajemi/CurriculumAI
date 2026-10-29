"""Public service exports for qa.fallback.

Exports keep callers independent of internal implementation filenames.
"""

from .common import FallbackResult, FallbackStatus
from .service import generate_tier2

__all__ = ['generate_tier2', 'FallbackResult', 'FallbackStatus']
