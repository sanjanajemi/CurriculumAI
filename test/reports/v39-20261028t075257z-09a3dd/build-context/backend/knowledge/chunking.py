"""Bounded character windows and overlap with segment-span metadata for traceable
citations.

Belongs to knowledge.
"""
from bisect import bisect_right
from dataclasses import dataclass, replace
import re
from urllib.parse import urlsplit, urlunsplit

from .cleaning import clean_text
from .chunking_config import ChunkingConfig, DEFAULT_CHUNKING_CONFIG
from .extraction.common import ExtractedContent, ExtractedSegment

_EXTRACTION_KEYS = {'document_title', 'page_count', 'slide_count', 'page_title', 'language',
                    'encoding', 'original_url', 'final_url', 'redirect_count'}
_SEGMENT_KEYS = {'kind', 'slide_title', 'style', 'heading_level', 'section_heading', 'element_id'}
_ERRORS = {
    'EMPTY_TEXT': 'The source contains no usable text after cleaning.',
    'INVALID_CONTENT': 'The extracted content or chunk configuration is invalid.',
    'CHUNK_LIMIT': 'The source exceeds the chunking safety limits.',
    'SOURCE_MISMATCH': 'The extracted content does not match the current source.',
    'SOURCE_NOT_FOUND': 'The source is no longer available.',
    'SOURCE_STATE': 'Chunks cannot be replaced for an indexed or pending-deletion source.',
    'STORAGE_FAILED': 'The source chunks could not be stored. Existing chunks were preserved.',
}


class ChunkingError(Exception):
    """Safe extraction/chunk-state or storage failure identified by a fixed code."""
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__(_ERRORS[code])


@dataclass(frozen=True)
class ChunkDraft:
    """Immutable pre-storage chunk with zero-based order and source locations.

    Metadata records contributing cleaned segments and offsets so citations remain
    traceable when several adjacent segments contribute to a single chunk.
    """
    source_id: str
    chunk_index: int
    text: str
    page_number: int | None
    slide_number: int | None
    locator: str
    metadata: dict


def _metadata_url(value):
    """Avoid duplicating credentials/query tokens in chunk metadata."""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return ''
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, '', ''))
    except ValueError:
        return ''


def _safe_metadata(values, keys):
    """Copy only whitelisted simple metadata values and strip credentials/query fragments
    from duplicated URLs.
    """
    result = {}
    for key in sorted(keys & values.keys()):
        value = values[key]
        if value is None or type(value) in (str, int, bool):
            result[key] = _metadata_url(value) if key.endswith('_url') and isinstance(value, str) else value
    return result


def _validate(content, config):
    """Check extraction/configuration types, location numbers and total segment/character
    budgets before building drafts.
    """
    if not isinstance(config, ChunkingConfig) or not isinstance(content, ExtractedContent):
        raise ChunkingError('INVALID_CONTENT')
    if (content.source_type not in ('PDF', 'PPTX', 'DOCX', 'WEBSITE')
            or not all(isinstance(value, str) for value in (
                content.source_id, content.title, content.original_filename, content.source_url))
            or not content.source_id or not isinstance(content.metadata, dict)
            or not isinstance(content.segments, (tuple, list))):
        raise ChunkingError('INVALID_CONTENT')
    if len(content.segments) > config.max_segments:
        raise ChunkingError('CHUNK_LIMIT')
    characters = 0
    for segment in content.segments:
        if (not isinstance(segment, ExtractedSegment) or not isinstance(segment.text, str)
                or not isinstance(segment.locator, str) or not isinstance(segment.metadata, dict)
                or any(value is not None and (type(value) is not int or value <= 0)
                       for value in (segment.page_number, segment.slide_number))):
            raise ChunkingError('INVALID_CONTENT')
        characters += len(segment.text)
        if characters > config.max_input_characters:
            raise ChunkingError('CHUNK_LIMIT')


def clean_extracted_content(content: ExtractedContent, *, config=None) -> ExtractedContent:
    """Copy extracted content with cleaned text and unchanged source locations.

    Args:
        content: Structured extraction result; input segments are not mutated.
        config: Optional ChunkingConfig used to validate input safety budgets.

    Returns:
        ExtractedContent retaining even empty segments so segment indexes remain
        traceable. Code/preformatted metadata requests spacing preservation.

    Raises:
        ChunkingError: Invalid/over-budget input or no usable text after cleaning.
    """
    _validate(content, DEFAULT_CHUNKING_CONFIG if config is None else config)
    segments = []
    for segment in content.segments:
        preserve = (segment.metadata.get('kind') in ('pre', 'code')
                    or 'code' in str(segment.metadata.get('style', '')).lower())
        segments.append(replace(segment, text=clean_text(segment.text, preserve_spacing=preserve)))
    if not any(segment.text.strip() for segment in segments):
        raise ChunkingError('EMPTY_TEXT')
    return replace(content, segments=tuple(segments))


def _groups(content):
    """Group consecutive cleaned segments by page, slide and section so overlap cannot
    silently cross source locations.
    """
    group = []
    previous_key = None
    for index, segment in enumerate(content.segments):
        metadata = _safe_metadata(segment.metadata, _SEGMENT_KEYS)
        preserve = (metadata.get('kind') in ('pre', 'code')
                    or 'code' in str(metadata.get('style', '')).lower())
        text = clean_text(segment.text, preserve_spacing=preserve)
        if not text:
            continue
        # A chunk cannot acquire one page/slide label while silently spanning a
        # different location. Adjacent paragraphs may share a section group.
        key = (segment.page_number, segment.slide_number, metadata.get('section_heading', ''))
        if group and key != previous_key:
            yield group
            group = []
        group.append((index, segment, text, metadata))
        previous_key = key
    if group:
        yield group


def _windows(text, config):
    """Yield advancing character windows, prefer late line/word boundaries and retain
    configured overlap without an infinite loop.
    """
    start = 0
    while start < len(text):
        end = min(start + config.size_chars, len(text))
        if end < len(text):
            # Prefer a line/word boundary in the latter half; always advance even
            # when the configured overlap is close to the size.
            floor = start + max(config.size_chars // 2, config.overlap_chars + 1)
            boundary = text.rfind('\n', floor, end)
            if boundary < 0:
                matches = list(re.finditer(r'\s', text[floor:end]))
                boundary = floor + matches[-1].start() if matches else -1
            if boundary >= 0:
                end = boundary + 1
        yield start, end
        if end == len(text):
            break
        start = end - config.overlap_chars


def build_chunks(content: ExtractedContent, *, config=None) -> tuple[ChunkDraft, ...]:
    """Return ordered, zero-based chunk drafts without database writes.

    Args:
        content: Structured extraction result; segment text is cleaned defensively
            even if the caller already used clean_extracted_content.
        config: Optional ChunkingConfig controlling character size, overlap and caps;
            these counts are not tokenizer tokens.

    Returns:
        Tuple of ChunkDraft objects indexed from zero in source order. Windows stay
        within page/slide/section groups. Location offsets refer to cleaned segment
        characters, not file bytes.

    Raises:
        ChunkingError: Invalid/empty content or exceeded input/window budgets.

    Input objects are not mutated. The storage service replaces old chunks separately.
    """
    config = DEFAULT_CHUNKING_CONFIG if config is None else config
    _validate(content, config)
    extraction_metadata = _safe_metadata(content.metadata, _EXTRACTION_KEYS)
    source_metadata = {
        'id': content.source_id, 'title': content.title, 'type': content.source_type,
        'original_filename': content.original_filename.replace('\\', '/').rsplit('/', 1)[-1],
        'url': _metadata_url(content.source_url),
    }
    chunks = []
    windows = 0
    for group_index, group in enumerate(_groups(content)):
        text = '\n\n'.join(item[2] for item in group)
        spans = []
        offset = 0
        for segment_index, segment, cleaned, metadata in group:
            spans.append((offset, offset + len(cleaned), segment_index, segment, metadata))
            offset += len(cleaned) + 2
        ends = [span[1] for span in spans]
        for start, end in _windows(text, config):
            windows += 1
            if windows > config.max_chunks:
                raise ChunkingError('CHUNK_LIMIT')
            chunk_text = text[start:end]
            if not chunk_text.strip():
                continue
            locations = []
            position = bisect_right(ends, start)
            while position < len(spans) and spans[position][0] < end:
                left, right, segment_index, segment, metadata = spans[position]
                covered_start, covered_end = max(start, left), min(end, right)
                # Offsets preserve which cleaned segment supports each part of a
                # window; overlap repeats context without losing citation location.
                locations.append({
                    'segment_index': segment_index, 'locator': segment.locator,
                    'page_number': segment.page_number, 'slide_number': segment.slide_number,
                    'cleaned_start': covered_start - left, 'cleaned_end': covered_end - left,
                    'chunk_start': covered_start - start, 'chunk_end': covered_end - start,
                    'extraction': metadata.copy(),
                })
                position += 1
            locators = list(dict.fromkeys(location['locator'] for location in locations if location['locator']))
            locator = '; '.join(locators)
            if len(locator) > 512:
                locator = locator[:511] + '…'
            chunks.append(ChunkDraft(
                source_id=content.source_id, chunk_index=len(chunks), text=chunk_text,
                page_number=group[0][1].page_number, slide_number=group[0][1].slide_number,
                locator=locator, metadata={
                    'source': source_metadata.copy(), 'extraction': extraction_metadata.copy(),
                    'locations': locations,
                    'chunking': {'strategy': 'characters-v1', 'size_chars': config.size_chars,
                                 'overlap_chars': config.overlap_chars, 'group_index': group_index,
                                 'char_start': start, 'char_end': end},
                },
            ))
    if not chunks:
        raise ChunkingError('EMPTY_TEXT')
    return tuple(chunks)
