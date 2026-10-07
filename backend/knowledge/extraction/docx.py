"""Document-order paragraph/table traversal with headings and merged-cell deduplication.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

import re

from docx import Document
from docx.text.paragraph import Paragraph

from .common import ExtractionError, SegmentCollector, check_office_package


def extract_docx(stream):
    """Validate expanded Office package limits and return document-order paragraphs/tables
    with heading/section locators.
    """
    check_office_package(stream)
    document = Document(stream)
    output = SegmentCollector()
    section_heading = ''

    def walk(container, prefix='', depth=0):
        """Traverse paragraph/table blocks recursively, retain heading context and skip
        repeated merged cells within a row.
        """
        nonlocal section_heading
        if depth > 20:
            raise ExtractionError('EXTRACTION_LIMIT')
        for index, block in enumerate(container.iter_inner_content(), 1):
            locator = f'{prefix}Block {index}'
            if isinstance(block, Paragraph):
                text = block.text
                style = block.style.name if block.style is not None else ''
                heading = re.fullmatch(r'Heading ([1-9])', style)
                if heading and text.strip():
                    section_heading = text
                if text.strip():
                    output.add(text, locator=locator, metadata={
                        'kind': 'heading' if heading else 'paragraph', 'style': style,
                        'heading_level': int(heading[1]) if heading else None,
                        'section_heading': section_heading,
                    })
            else:
                for row_number, row in enumerate(block.rows, 1):
                    seen_cells = set()
                    for cell_number, cell in enumerate(row.cells, 1):
                        # Merged cells can appear more than once in a row.
                        if cell._tc in seen_cells:
                            continue
                        seen_cells.add(cell._tc)
                        walk(cell, f'{locator} / Row {row_number} / Cell {cell_number} / ', depth + 1)

    walk(document)
    return output.finish(), {'document_title': document.core_properties.title or ''}
