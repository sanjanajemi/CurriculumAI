"""Source-type dispatcher returning structured raw content; no database writes or status
changes.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from ..models import KnowledgeSource
from .common import ExtractedContent, ExtractionError
from .docx import extract_docx
from .pdf import extract_pdf
from .pptx import extract_pptx
from .web import extract_website


def extract_source(source: KnowledgeSource) -> ExtractedContent:
    """Dispatch by registered source type, open private storage through Django and return a
    common contract with safe parser errors.
    
    Returns:
        ExtractedContent carrying ordered raw segments and source-location metadata.
    
    Raises:
        ExtractionError with fixed administrator-safe messages for parser/fetch
        errors.
    
    Effects:
        Reads private file storage or fetches a safe public website; no database
        write.
        It neither creates chunks nor changes source status.
    """
    extractors = {'PDF': extract_pdf, 'PPTX': extract_pptx, 'DOCX': extract_docx}
    if source.source_type not in (*extractors, 'WEBSITE'):
        raise ExtractionError('UNSUPPORTED_SOURCE')
    try:
        if source.source_type == 'WEBSITE':
            segments, metadata = extract_website(source.source_url)
        else:
            if not source.file:
                raise ExtractionError('UNREADABLE_DOCUMENT')
            # Storage API works without exposing or depending on a filesystem path.
            with source.file.storage.open(source.file.name, 'rb') as stream:
                segments, metadata = extractors[source.source_type](stream)
        return ExtractedContent(
            source_id=str(source.pk), source_type=source.source_type, title=source.title,
            original_filename=source.original_filename, source_url=source.source_url,
            segments=segments, metadata=metadata,
        )
    except ExtractionError:
        raise
    except Exception:
        # Parser/storage exception strings can contain filenames, URLs or internals.
        code = 'WEBSITE_FETCH_FAILED' if source.source_type == 'WEBSITE' else 'UNREADABLE_DOCUMENT'
        raise ExtractionError(code) from None
