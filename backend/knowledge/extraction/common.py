"""Shared raw segment contracts, extraction budgets and fixed safe domain errors.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from dataclasses import dataclass, field
import zipfile


MAX_TEXT_CHARACTERS = 10_000_000
MAX_SEGMENTS = 100_000
MAX_DOCUMENT_UNITS = 10_000
MAX_PACKAGE_BYTES = 200 * 1024 * 1024

ERROR_MESSAGES = {
    'UNSUPPORTED_SOURCE': 'This source type is not supported for extraction.',
    'UNREADABLE_DOCUMENT': 'The document is corrupt, unsupported or cannot be read.',
    'ENCRYPTED_DOCUMENT': 'Password-protected documents cannot be extracted.',
    'EMPTY_TEXT': 'The source contains no extractable text. OCR is not supported.',
    'EXTRACTION_LIMIT': 'The document exceeds the extraction safety limits.',
    'UNSAFE_URL': 'The website address is not a permitted public HTTP or HTTPS destination.',
    'UNSAFE_REDIRECT': 'The website redirected to an unsafe destination.',
    'REDIRECT_LIMIT': 'The website exceeded the redirect limit.',
    'WEBSITE_TIMEOUT': 'The website did not respond within the extraction time limits.',
    'WEBSITE_FETCH_FAILED': 'The website could not be fetched securely.',
    'INVALID_RESPONSE': 'The website returned an invalid or unsupported response.',
    'RESPONSE_TOO_LARGE': 'The website response exceeds the extraction size limit.',
}


class ExtractionError(Exception):
    """Only fixed, administrator-safe messages are exposed by this contract."""
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__(ERROR_MESSAGES[code])


@dataclass(frozen=True)
class ExtractedSegment:
    """Raw ordered text unit with optional one-based page/slide and structural metadata.
    
    Extractors preserve locations without cleaning, summarizing or persisting text.
    """
    text: str
    page_number: int | None = None
    slide_number: int | None = None
    locator: str = ''
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedContent:
    """Provider-independent raw extraction result for one registered source.
    
    Downstream cleaning/chunking use this shape regardless of PDF, PPTX, DOCX or
    website.
    """
    source_id: str
    source_type: str
    title: str
    original_filename: str
    source_url: str
    segments: tuple[ExtractedSegment, ...]
    metadata: dict = field(default_factory=dict)


class SegmentCollector:
    """Accumulate ordered raw segments under common memory/size safety limits.
    
    Empty extractable content is a controlled error rather than fabricated source text.
    """
    def __init__(self):
        """Initialize raw segment storage and total character counting for bounded
        extraction.
        """
        self.segments = []
        self.characters = 0

    def add(self, text, **location):
        """Count raw characters and enforce segment/character caps before appending text
        with its location metadata.
        """
        self.characters += len(text)
        if self.characters > MAX_TEXT_CHARACTERS or len(self.segments) >= MAX_SEGMENTS:
            raise ExtractionError('EXTRACTION_LIMIT')
        self.segments.append(ExtractedSegment(text=text, **location))

    def finish(self):
        # Whitespace is inspected for emptiness only, never rewritten.
        """Reject completely unextractable content without inventing text; return ordered
        raw segments without cleaning them.
        """
        if not any(segment.text.strip() for segment in self.segments):
            raise ExtractionError('EMPTY_TEXT')
        return tuple(self.segments)


def check_office_package(stream):
    """Bound expanded ZIP size before Office parsers read package parts."""
    stream.seek(0)
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        if (len(entries) > MAX_DOCUMENT_UNITS
                or sum(entry.file_size for entry in entries) > MAX_PACKAGE_BYTES
                or any(entry.flag_bits & 1 for entry in entries)):
            raise ExtractionError('EXTRACTION_LIMIT')
    stream.seek(0)
