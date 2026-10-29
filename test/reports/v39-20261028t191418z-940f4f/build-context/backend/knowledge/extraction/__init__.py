"""Public service exports for knowledge.extraction.

Exports keep callers independent of internal implementation filenames.
"""

from .common import ExtractedContent, ExtractedSegment, ExtractionError
from .service import extract_source

__all__ = ['extract_source', 'ExtractedContent', 'ExtractedSegment', 'ExtractionError']
