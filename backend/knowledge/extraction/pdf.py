"""Page-ordered PDF text extraction with one-based page numbers; scanned-image OCR is
unsupported.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from pypdf import PdfReader

from .common import ExtractionError, MAX_DOCUMENT_UNITS, SegmentCollector


def extract_pdf(stream):
    """Reject encrypted/oversized PDFs and collect raw page text with one-based page
    numbers, without OCR.
    """
    reader = PdfReader(stream)
    if reader.is_encrypted:
        raise ExtractionError('ENCRYPTED_DOCUMENT')
    if len(reader.pages) > MAX_DOCUMENT_UNITS:
        raise ExtractionError('EXTRACTION_LIMIT')
    output = SegmentCollector()
    for number, page in enumerate(reader.pages, 1):
        output.add(page.extract_text() or '', page_number=number,
                   locator=f'Page {number}', metadata={'kind': 'page'})
    title = str(reader.metadata.title or '') if reader.metadata else ''
    return output.finish(), {'page_count': len(reader.pages), 'document_title': title}
