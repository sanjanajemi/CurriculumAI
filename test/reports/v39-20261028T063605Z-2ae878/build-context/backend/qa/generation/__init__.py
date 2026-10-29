"""Public service exports for qa.generation.

Exports keep callers independent of internal implementation filenames.
"""

from .common import CitationSnapshot, GenerationError, GenerationProvider, GenerationResult
from .service import generate_tier1

__all__ = ['generate_tier1', 'GenerationError', 'GenerationProvider',
           'GenerationResult', 'CitationSnapshot']
