"""Slide-ordered text, nested groups and tables; one-based slide numbers and no image OCR.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .common import ExtractionError, MAX_DOCUMENT_UNITS, SegmentCollector, check_office_package


def _shape_text(shapes, depth=0):
    """Yield ordinary text frames, table text and nested group text with a bounded
    recursion depth.
    """
    if depth > 20:
        raise ExtractionError('EXTRACTION_LIMIT')
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shape_text(shape.shapes, depth + 1)
        elif shape.has_text_frame:
            yield shape.text_frame.text
        elif shape.has_table:
            for row in shape.table.rows:
                yield '\t'.join(cell.text for cell in row.cells)


def extract_pptx(stream):
    """Check the Office package and collect each slide's text/title with one-based slide
    metadata.
    """
    check_office_package(stream)
    presentation = Presentation(stream)
    if len(presentation.slides) > MAX_DOCUMENT_UNITS:
        raise ExtractionError('EXTRACTION_LIMIT')
    output = SegmentCollector()
    for number, slide in enumerate(presentation.slides, 1):
        title = slide.shapes.title.text if slide.shapes.title is not None else ''
        output.add('\n'.join(_shape_text(slide.shapes)), slide_number=number,
                   locator=f'Slide {number}', metadata={'kind': 'slide', 'slide_title': title})
    return output.finish(), {'slide_count': len(presentation.slides),
                             'document_title': presentation.core_properties.title or ''}
