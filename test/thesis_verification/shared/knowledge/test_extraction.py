"""Synthetic document and mocked website extraction with location and SSRF checks."""
import io
from pathlib import Path
import socket
import ssl
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from docx import Document
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
import urllib3
from urllib3 import HTTPConnectionPool as RealHTTPConnectionPool

from knowledge.extraction import ExtractionError, extract_source
from knowledge.extraction import web
from knowledge.models import DocumentChunk, KnowledgeSource


def pdf_bytes(texts):
    """Build a small in-memory PDF fixture without relying on uploaded private material."""
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        if text:
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
            content = DecodedStreamObject()
            escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            content.set_data(f'BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET'.encode('ascii'))
            page[NameObject('/Contents')] = writer._add_object(content)
    writer.add_metadata({'/Title': 'PDF lecture'})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def pptx_bytes(empty=False):
    """Build an in-memory slide-deck fixture with known slide text/locations."""
    presentation = Presentation()
    presentation.core_properties.title = 'PPTX lecture'
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    if not empty:
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = '  Scala\nPattern matching  '
        group = slide.shapes.add_group_shape()
        group.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1)).text = 'Grouped text'
        table = slide.shapes.add_table(1, 2, Inches(1), Inches(4), Inches(4), Inches(1)).table
        table.cell(0, 0).text = 'val'
        table.cell(0, 1).text = 'var'
        presentation.slides.add_slide(presentation.slide_layouts[6])
        presentation.slides.add_slide(presentation.slide_layouts[6]).shapes.add_textbox(
            Inches(1), Inches(1), Inches(4), Inches(1)).text = 'Third slide'
    output = io.BytesIO()
    presentation.save(output)
    return output.getvalue()


def docx_bytes(empty=False):
    """Build an in-memory Word fixture with known paragraph/table order."""
    document = Document()
    document.core_properties.title = 'DOCX lecture'
    if not empty:
        document.add_heading('Pattern matching', level=1)
        document.add_paragraph('  Match values.\nKeep raw whitespace.  ')
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = 'First cell'
        table.cell(0, 1).text = 'Second cell'
        nested = table.cell(0, 1).add_table(rows=1, cols=1)
        nested.cell(0, 0).text = 'Nested cell'
        document.add_paragraph('After table')
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def file_source(kind, data):
    """Register a file fixture in temporary test storage for extraction."""
    source = KnowledgeSource(title='Lecture', source_type=kind,
                             original_filename='lecture.' + kind.lower(), file='private/file')
    source.file.storage = Mock()
    source.file.storage.open.side_effect = lambda *args: io.BytesIO(data)
    return source


def response(body=b'<html><body><p>Scala notes</p></body></html>', status=200, headers=None):
    """Construct controlled SDK/HTTP response data for adapter validation."""
    return urllib3.HTTPResponse(body=io.BytesIO(body), status=status,
                               headers={'Content-Type': 'text/html; charset=utf-8'} if headers is None else headers,
                               preload_content=False)


def dns_answer(address='8.8.8.8'):
    """Construct a DNS-answer fixture to test destination validation without live
    resolution.
    """
    family = socket.AF_INET6 if ':' in address else socket.AF_INET
    sockaddr = (address, 443, 0, 0) if family == socket.AF_INET6 else (address, 443)
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', sockaddr)


class FileExtractionTests(SimpleTestCase):
    def assert_failure(self, source, code):
        """Assert the controlled operation fails with the expected safe category."""
        with self.assertRaises(ExtractionError) as caught:
            extract_source(source)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn('private/file', str(caught.exception))












class WebsiteExtractionTests(SimpleTestCase):
    def setUp(self):
        self.dns = patch('knowledge.extraction.web.socket.getaddrinfo', return_value=[dns_answer()]).start()
        self.https_pool = patch('knowledge.extraction.web.urllib3.HTTPSConnectionPool').start()
        self.http_pool = patch('knowledge.extraction.web.urllib3.HTTPConnectionPool').start()
        self.addCleanup(patch.stopall)
        self.pool = self.https_pool.return_value
        self.pool.request.side_effect = lambda *args, **kwargs: response()
        self.http_pool.return_value.request.side_effect = lambda *args, **kwargs: response()

    def extract(self, url='https://course.example.org/scala'):
        """Exercise extraction with controlled fixture input and mocked acquisition."""
        return extract_source(KnowledgeSource(title='Website', source_type='WEBSITE', source_url=url))

    def assert_failure(self, code, url='https://course.example.org/scala'):
        """Assert the controlled operation fails with the expected safe category."""
        with self.assertRaises(ExtractionError) as caught:
            self.extract(url)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn('secret', str(caught.exception))






















class ExtractionPersistenceTests(TestCase):
    def setUp(self):
        root = Path(settings.BASE_DIR) / 'media'
        root.mkdir(exist_ok=True)
        self.temporary = TemporaryDirectory(prefix='phase8-tests-', dir=root)
        self.addCleanup(self.temporary.cleanup)
        override = override_settings(MEDIA_ROOT=self.temporary.name)
        override.enable()
        self.addCleanup(override.disable)




# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
