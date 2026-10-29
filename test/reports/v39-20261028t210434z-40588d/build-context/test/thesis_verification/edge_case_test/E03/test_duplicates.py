"""Thesis case E03: actual assertions moved from test.backend.knowledge.test_duplicates."""
from test.thesis_verification.shared.knowledge.test_duplicates import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_duplicates import DuplicateApiTests as _DuplicateApiTestsFixture


class DuplicateApiTests(_DuplicateApiTestsFixture):
    def test_same_bytes_same_name_and_renamed_all_formats(self):
        """Each supported binary format rejects both same-name and renamed copies."""
        for extension in ('pdf', 'pptx', 'docx'):
            data = sample_file('original.' + extension).read()
            self.assertEqual(self.upload('original.' + extension, data).status_code, 201)
            count = KnowledgeSource.objects.count()
            self.assert_duplicate(self.upload('original.' + extension, data), count)
            self.assert_duplicate(self.upload('renamed.' + extension, data), count)
