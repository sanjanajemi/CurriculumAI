"""Thesis case U02: actual assertions moved from test.backend.knowledge.test_chunking."""
from test.thesis_verification.shared.knowledge.test_chunking import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_chunking import ChunkingTests as _ChunkingTestsFixture


class ChunkingTests(_ChunkingTestsFixture):
    def test_size_hard_splits_order_and_zero_based_indexes(self):
        chunks = build_chunks(content('abcdefghijklmnopqrstuvwxy'),
                              config=ChunkingConfig(size_chars=10, overlap_chars=0))
        self.assertEqual([chunk.text for chunk in chunks], ['abcdefghij', 'klmnopqrst', 'uvwxy'])
        self.assertEqual([chunk.chunk_index for chunk in chunks], [0, 1, 2])
        self.assertTrue(all(len(chunk.text) <= 10 for chunk in chunks))

    def test_exact_overlap_and_reconstruction(self):
        chunks = build_chunks(content('abcdefghijklmnopqrstuvwxyz'),
                              config=ChunkingConfig(size_chars=10, overlap_chars=3))
        self.assertEqual([chunk.text for chunk in chunks], ['abcdefghij', 'hijklmnopq', 'opqrstuvwx', 'vwxyz'])
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-3:], second.text[:3])
        self.assertEqual(chunks[0].text + ''.join(chunk.text[3:] for chunk in chunks[1:]), 'abcdefghijklmnopqrstuvwxyz')

    def test_default_size_and_overlap_on_long_scala_content(self):
        text = '\n'.join(f'val item_{index} = List(1, 2, 3).map(x => x * 2) // keep Scala syntax'
                         for index in range(80))
        chunks = build_chunks(content(text))
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk.text) <= 1200 for chunk in chunks))
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-200:], second.text[:200])
        reconstructed = chunks[0].text + ''.join(chunk.text[200:] for chunk in chunks[1:])
        self.assertEqual(reconstructed, text)

    def test_preserve_source_extraction_and_code_metadata_without_system_fields(self):
        raw = replace(content(ExtractedSegment('x  y', locator='Block 1', metadata={
            'kind': 'pre', 'heading_level': 2, 'section_heading': 'Code', 'element_id': 'sample',
            'file_path': 'C:\\private\\secret', 'headers': {'Authorization': 'secret'}}),
            source_type='WEBSITE', metadata={'page_title': 'Scala page', 'language': 'en',
                'final_url': 'https://example.org/notes?token=secret#secret',
                'document_title': 'Lecture', 'server_ip': '10.0.0.1', 'password': 'secret'}),
            source_url='https://example.org/notes?key=secret#secret')
        chunk = build_chunks(raw)[0]
        self.assertEqual(chunk.text, 'x  y')
        self.assertEqual(chunk.metadata['source']['url'], 'https://example.org/notes')
        self.assertEqual(chunk.metadata['source']['title'], 'Scala lecture')
        self.assertEqual(chunk.metadata['extraction']['final_url'], 'https://example.org/notes')
        self.assertEqual(chunk.metadata['extraction']['page_title'], 'Scala page')
        self.assertNotIn('secret', json.dumps(chunk.metadata))
        self.assertEqual(chunk.metadata['locations'][0]['extraction']['heading_level'], 2)
