"""Thesis case E01: actual assertions moved from test.backend.knowledge.test_uploads."""
from test.thesis_verification.shared.knowledge.test_uploads import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_uploads import SourceValidationTests as _SourceValidationTestsFixture
from test.thesis_verification.shared.knowledge.test_uploads import SourceUploadTests as _SourceUploadTestsFixture


class SourceValidationTests(_SourceValidationTestsFixture):
    def test_content_markers_reject_mismatched_files_without_reading_office_xml(self):
        for name, data in (('notes.pdf', b'<html>not a PDF</html>'), ('notes.docx', b'not a ZIP'),
                           ('notes.pptx', office_bytes('word/document.xml')),
                           ('notes.docx', office_bytes('ppt/presentation.xml'))):
            with self.assertRaises(InvalidSourceInput):
                validate_upload(SimpleUploadedFile(name, data))
        pptx, docx = sample_file('notes.pptx'), sample_file('notes.docx')
        with patch.object(zipfile.ZipFile, 'open', side_effect=AssertionError('No extraction permitted')):
            self.assertEqual(validate_upload(pptx)[1], 'PPTX')
            self.assertEqual(validate_upload(docx)[1], 'DOCX')

    def test_file_size_exact_boundary_and_empty_files(self):
        """Enforce decimal 200 MB for all formats without allocating large fixtures."""
        limit = settings.KNOWLEDGE_MAX_FILE_BYTES
        self.assertEqual(limit, 200_000_000)
        for name, source_type in (('boundary.pdf', 'PDF'), ('boundary.pptx', 'PPTX'),
                                  ('boundary.docx', 'DOCX')):
            for size in (150_000_000, limit - 1, limit):
                with self.subTest(name=name, size=size):
                    tiny_file = sample_file(name)
                    upload = UploadedFile(file=tiny_file.file, name=name, size=size)
                    self.assertEqual(validate_upload(upload)[1], source_type)
            for size in (limit + 1, 209_715_200):
                with self.subTest(name=name, rejected_size=size):
                    upload.size = size
                    with self.assertRaises(InvalidSourceInput) as rejected:
                        validate_upload(upload)
                    self.assertIn('200 MB', rejected.exception.errors['file'][0])
        with self.assertRaises(InvalidSourceInput):
            validate_upload(SimpleUploadedFile('empty.pdf', b''))


class SourceUploadTests(_SourceUploadTestsFixture):
    def test_missing_empty_unsupported_and_mismatched_files_rejected(self):
        self.assertEqual(self.mutate('/api/knowledge/sources/upload/', {}, format='multipart').status_code, 400)
        for upload in (SimpleUploadedFile('empty.pdf', b''), SimpleUploadedFile('lecture.exe', b'%PDF-1.7\n'),
                       SimpleUploadedFile('lecture.pdf', b'not a PDF'), SimpleUploadedFile('lecture.docx', b'not a ZIP')):
            self.assertEqual(self.upload(upload).status_code, 400)
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])

    def test_actual_stream_limit_returns_413_without_file_or_source(self):
        with override_settings(KNOWLEDGE_MAX_FILE_BYTES=32, FILE_UPLOAD_MAX_MEMORY_SIZE=1):
            response = self.upload(SimpleUploadedFile('large.pdf', b'%PDF-1.7\n' + b'x' * 40))
        self.assertEqual(response.status_code, 413)
        self.assertIn('200 MB', response.json()['detail'])
        self.assertFalse(KnowledgeSource.objects.exists())
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(list(Path(settings.FILE_UPLOAD_TEMP_DIR).iterdir()), [])
