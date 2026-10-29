"""Thesis case U01: actual assertions moved from test.backend.knowledge.test_extraction."""
from test.thesis_verification.shared.knowledge.test_extraction import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_extraction import FileExtractionTests as _FileExtractionTestsFixture


class FileExtractionTests(_FileExtractionTestsFixture):
    def test_pdf_raw_text_page_numbers_and_document_title(self):
        source = file_source('PDF', pdf_bytes(['First page', '', '  Third page  ']))
        result = extract_source(source)
        self.assertEqual([segment.page_number for segment in result.segments], [1, 2, 3])
        self.assertEqual([segment.text for segment in result.segments], ['First page', '', '  Third page  '])
        self.assertEqual(result.metadata, {'page_count': 3, 'document_title': 'PDF lecture'})
        self.assertEqual(result.source_id, str(source.pk))
        self.assertEqual(result.title, 'Lecture')
        self.assertEqual(result.original_filename, 'lecture.pdf')
        self.assertTrue(all(segment.slide_number is None for segment in result.segments))
        self.assertEqual(result.segments[2].locator, 'Page 3')

    def test_pptx_slide_order_group_and_table_text(self):
        result = extract_source(file_source('PPTX', pptx_bytes()))
        self.assertEqual([segment.slide_number for segment in result.segments], [1, 2, 3])
        self.assertEqual(result.segments[0].text, '  Scala\nPattern matching  \nGrouped text\nval\tvar')
        self.assertEqual(result.segments[1].text, '')
        self.assertEqual(result.segments[2].text, 'Third slide')
        self.assertEqual(result.metadata['document_title'], 'PPTX lecture')
        self.assertEqual(result.segments[2].locator, 'Slide 3')

    def test_docx_order_headings_paragraphs_and_nested_tables(self):
        result = extract_source(file_source('DOCX', docx_bytes()))
        self.assertEqual([segment.text for segment in result.segments], [
            'Pattern matching', '  Match values.\nKeep raw whitespace.  ',
            'First cell', 'Second cell', 'Nested cell', 'After table'])
        self.assertEqual(result.segments[0].metadata['heading_level'], 1)
        self.assertEqual(result.segments[-1].metadata['section_heading'], 'Pattern matching')
        self.assertIn('Row 1 / Cell 2', result.segments[4].locator)
        self.assertEqual(result.metadata['document_title'], 'DOCX lecture')
