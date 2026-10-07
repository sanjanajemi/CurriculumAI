"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from dataclasses import replace
import json
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from chat.models import Citation, Conversation, Message
from .cleaning import clean_text
from .chunking import ChunkingError, build_chunks
from .chunking_config import ChunkingConfig, DEFAULT_CHUNKING_CONFIG
from .chunk_storage import store_chunks
from .extraction import ExtractedContent, ExtractedSegment, extract_source
from .models import DocumentChunk, KnowledgeSource
from .test_extraction import docx_bytes, file_source, pdf_bytes, pptx_bytes


def content(*segments, source=None, source_type='DOCX', metadata=None):
    """Construct a structured extracted-content fixture for cleaning/chunking checks."""
    return ExtractedContent(
        source_id=str(source.pk) if source else str(uuid.UUID(int=1)),
        source_type=source.source_type if source else source_type,
        title=source.title if source else 'Scala lecture',
        original_filename=source.original_filename if source else 'lecture.docx',
        source_url=source.source_url if source else '',
        segments=tuple(segment if isinstance(segment, ExtractedSegment) else ExtractedSegment(segment)
                       for segment in segments), metadata=metadata or {},
    )


class CleaningTests(SimpleTestCase):
    """Regression scenarios for Cleaning Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_prose_whitespace_and_repeated_blank_lines(self):
        """Verify prose whitespace and repeated blank lines."""
        self.assertEqual(clean_text(' One   two\u00a0three  \r\n\r\n\r\nNext\rline '),
                         'One two three\n\nNext\nline')

    def test_control_noise_and_line_separators(self):
        """Verify control noise and line separators."""
        self.assertEqual(clean_text('\ufeffA\x00B\x7f\x0cC\u2028D'), 'AB\nC\nD')
        self.assertEqual(clean_text(''), '')
        self.assertEqual(clean_text(' \r\n\x00\ufeff'.replace('\ufeff', '')), '')

    def test_scala_indentation_operators_comments_and_strings_preserved(self):
        """Verify scala indentation operators comments and strings preserved."""
        code = 'def twice(x: Int) =\n  val label = "a  b"\n  // keep: < > ++ :: && ||\n  x * 2 => x != 0'
        self.assertEqual(clean_text(code), code)
        self.assertEqual(clean_text('val table = "x\\ty"\t// table'), 'val table = "x\\ty"\t// table')

    def test_multiline_strings_and_fences_preserve_blank_lines(self):
        """Verify multiline strings and fences preserve blank lines."""
        code = 'val text = """first\n\n\nlast"""\n  println(text)'
        self.assertEqual(clean_text(code), code)
        raw_literal = '"""first\n\n\nlast"""'
        self.assertEqual(clean_text(raw_literal), raw_literal)
        fence = '```scala\nval x = 1\n\n\nprintln(x)\n```'
        self.assertEqual(clean_text(fence), fence)

    def test_inline_code_quoted_spaces_and_unicode_punctuation(self):
        """Verify inline code quoted spaces and unicode punctuation."""
        text = 'Use   `a  +  b`   with "two  spaces". Keep “quotes”, λ and +/-.'
        self.assertEqual(clean_text(text), 'Use `a  +  b` with "two  spaces". Keep “quotes”, λ and +/-.')

    def test_explicit_spacing_preservation_and_idempotence(self):
        """Verify explicit spacing preservation and idempotence."""
        self.assertEqual(clean_text('some   words', preserve_spacing=True), 'some   words')
        for text in ('A   B\n\n\nC', '  println("a  b")', 'val x = 1\r\n  x + 2'):
            cleaned = clean_text(text)
            self.assertEqual(clean_text(cleaned), cleaned)


class ChunkingTests(SimpleTestCase):
    """Regression scenarios for Chunking Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_initial_config_and_invalid_configurations(self):
        """Verify initial config and invalid configurations."""
        self.assertEqual((DEFAULT_CHUNKING_CONFIG.size_chars, DEFAULT_CHUNKING_CONFIG.overlap_chars), (1200, 200))
        for size, overlap in ((0, 0), (-1, 0), (5, 5), (5, 6), (5, -1), (True, 0), (5, 1.5)):
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                ChunkingConfig(size_chars=size, overlap_chars=overlap)
        with self.assertRaises(ChunkingError):
            build_chunks(content('Text'), config={'size': 10})

    def test_size_hard_splits_order_and_zero_based_indexes(self):
        """Verify size hard splits order and zero based indexes."""
        chunks = build_chunks(content('abcdefghijklmnopqrstuvwxy'),
                              config=ChunkingConfig(size_chars=10, overlap_chars=0))
        self.assertEqual([chunk.text for chunk in chunks], ['abcdefghij', 'klmnopqrst', 'uvwxy'])
        self.assertEqual([chunk.chunk_index for chunk in chunks], [0, 1, 2])
        self.assertTrue(all(len(chunk.text) <= 10 for chunk in chunks))

    def test_exact_overlap_and_reconstruction(self):
        """Verify exact overlap and reconstruction."""
        chunks = build_chunks(content('abcdefghijklmnopqrstuvwxyz'),
                              config=ChunkingConfig(size_chars=10, overlap_chars=3))
        self.assertEqual([chunk.text for chunk in chunks], ['abcdefghij', 'hijklmnopq', 'opqrstuvwx', 'vwxyz'])
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-3:], second.text[:3])
        self.assertEqual(chunks[0].text + ''.join(chunk.text[3:] for chunk in chunks[1:]), 'abcdefghijklmnopqrstuvwxyz')

    def test_default_size_and_overlap_on_long_scala_content(self):
        """Verify default size and overlap on long scala content."""
        text = '\n'.join(f'val item_{index} = List(1, 2, 3).map(x => x * 2) // keep Scala syntax'
                         for index in range(80))
        chunks = build_chunks(content(text))
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk.text) <= 1200 for chunk in chunks))
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-200:], second.text[:200])
        reconstructed = chunks[0].text + ''.join(chunk.text[200:] for chunk in chunks[1:])
        self.assertEqual(reconstructed, text)

    def test_chunk_location_offsets_match_cleaned_segment_slices(self):
        """Verify chunk location offsets match cleaned segment slices."""
        segments = [ExtractedSegment('one two three four', locator='Block 1'),
                    ExtractedSegment('five six seven eight', locator='Block 2'),
                    ExtractedSegment('nine ten eleven', locator='Block 3')]
        raw = content(*segments)
        chunks = build_chunks(raw, config=ChunkingConfig(size_chars=20, overlap_chars=4))
        for chunk in chunks:
            for location in chunk.metadata['locations']:
                original = clean_text(segments[location['segment_index']].text)
                self.assertEqual(chunk.text[location['chunk_start']:location['chunk_end']],
                                 original[location['cleaned_start']:location['cleaned_end']])
        reconstructed = chunks[0].text + ''.join(chunk.text[4:] for chunk in chunks[1:])
        self.assertEqual(reconstructed, '\n\n'.join(segment.text for segment in segments))

    def test_prefer_line_then_word_boundary_within_size(self):
        """Verify prefer line then word boundary within size."""
        config = ChunkingConfig(size_chars=12, overlap_chars=2)
        chunks = build_chunks(content('abcde\nfg hij klm nop'), config=config)
        self.assertEqual(chunks[0].text, 'abcde\nfg ')
        self.assertTrue(all(len(chunk.text) <= 12 for chunk in chunks))
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-2:], second.text[:2])

    def test_page_and_slide_boundaries_never_mix(self):
        """Verify page and slide boundaries never mix."""
        for field, source_type in (('page_number', 'PDF'), ('slide_number', 'PPTX')):
            segments = [ExtractedSegment('First', locator='One', **{field: 1}),
                        ExtractedSegment('', **{field: 2}),
                        ExtractedSegment('Third', locator='Three', **{field: 3})]
            chunks = build_chunks(content(*segments, source_type=source_type))
            self.assertEqual([getattr(chunk, field) for chunk in chunks], [1, 3])
            self.assertEqual([chunk.text for chunk in chunks], ['First', 'Third'])
            self.assertEqual(chunks[1].metadata['locations'][0]['segment_index'], 2)

    def test_adjacent_segments_pack_with_all_locators_and_offsets(self):
        """Verify adjacent segments pack with all locators and offsets."""
        raw = content(ExtractedSegment('First', locator='Block 1', metadata={'section_heading': 'Scala'}),
                      ExtractedSegment('Second', locator='Block 2', metadata={'section_heading': 'Scala'}))
        chunks = build_chunks(raw)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].text, 'First\n\nSecond')
        self.assertEqual(chunks[0].locator, 'Block 1; Block 2')
        first, second = chunks[0].metadata['locations']
        self.assertEqual((first['chunk_start'], first['chunk_end']), (0, 5))
        self.assertEqual((second['chunk_start'], second['chunk_end']), (7, 13))
        self.assertEqual(second['extraction']['section_heading'], 'Scala')

    def test_section_boundaries_remain_separate(self):
        """Verify section boundaries remain separate."""
        raw = content(ExtractedSegment('First', metadata={'section_heading': 'Values'}),
                      ExtractedSegment('Second', metadata={'section_heading': 'Patterns'}))
        self.assertEqual([chunk.text for chunk in build_chunks(raw)], ['First', 'Second'])

    def test_deterministic_output_without_mutating_extracted_content(self):
        """Verify deterministic output without mutating extracted content."""
        raw = content(ExtractedSegment('One   two', metadata={'kind': 'paragraph'}))
        self.assertEqual(build_chunks(raw), build_chunks(raw))
        self.assertEqual(raw.segments[0].text, 'One   two')
        self.assertEqual(raw.segments[0].metadata, {'kind': 'paragraph'})

    def test_preserve_source_extraction_and_code_metadata_without_system_fields(self):
        """Verify preserve source extraction and code metadata without system fields."""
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

    def test_long_locator_label_is_bounded_full_location_remains(self):
        """Verify long locator label is bounded full location remains."""
        locator = 'Section ' + 'x' * 600
        chunk = build_chunks(content(ExtractedSegment('Text', locator=locator)))[0]
        self.assertEqual(len(chunk.locator), 512)
        self.assertEqual(chunk.metadata['locations'][0]['locator'], locator)

    def test_empty_and_invalid_content_handled(self):
        """Verify empty and invalid content handled."""
        for raw in (content(), content('  \r\n\x00'), content('', '', '')):
            with self.assertRaises(ChunkingError) as caught:
                build_chunks(raw)
            self.assertEqual(caught.exception.code, 'EMPTY_TEXT')
        with self.assertRaises(ChunkingError):
            build_chunks(content(ExtractedSegment('Text', page_number=-1)))

    def test_safety_limits_and_high_overlap_terminate(self):
        """Verify safety limits and high overlap terminate."""
        with self.assertRaises(ChunkingError):
            build_chunks(content('abcdef'), config=ChunkingConfig(size_chars=5, overlap_chars=4, max_chunks=1))
        with self.assertRaises(ChunkingError):
            build_chunks(content('abcdef'), config=ChunkingConfig(max_input_characters=5))
        chunks = build_chunks(content('abcdefghijkl'), config=ChunkingConfig(size_chars=5, overlap_chars=4))
        self.assertEqual(len(chunks), 8)
        self.assertEqual(chunks[-1].text, 'hijkl')

    def test_real_phase8_parser_outputs_flow_into_cleaning_and_chunking(self):
        """Verify real phase8 parser outputs flow into cleaning and chunking."""
        for kind, data in [('PDF', pdf_bytes(['Scala   values', 'val x = 1'])),
                           ('PPTX', pptx_bytes()), ('DOCX', docx_bytes())]:
            with self.subTest(kind=kind):
                extracted = extract_source(file_source(kind, data))
                chunks = build_chunks(extracted)
                self.assertTrue(chunks)
                self.assertTrue(all(chunk.source_id == extracted.source_id for chunk in chunks))
                self.assertTrue(all(chunk.metadata['extraction']['document_title'] for chunk in chunks))
                self.assertTrue(all(len(chunk.text) <= DEFAULT_CHUNKING_CONFIG.size_chars for chunk in chunks))


class ChunkStorageTests(TestCase):
    """Regression scenarios for Chunk Storage Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated ChunkStorageTests fixtures for repeatable regression checks."""
        self.source = KnowledgeSource.objects.create(
            title='Scala lecture', source_type='PDF', file='knowledge_sources/fixture.pdf',
            original_filename='lecture.pdf')
        self.config = ChunkingConfig(size_chars=10, overlap_chars=2)

    def test_create_chunks_in_order_with_metadata_and_source_lock(self):
        """Verify create chunks in order with metadata and source lock."""
        raw = content(ExtractedSegment('abcdefghijklmno', page_number=2, locator='Page 2'), source=self.source)
        with CaptureQueriesContext(connection) as queries:
            chunks = store_chunks(self.source, raw, config=self.config)
        self.assertTrue(any('FOR UPDATE' in query['sql'] for query in queries))
        self.assertEqual([chunk.chunk_index for chunk in chunks], [0, 1])
        self.assertEqual(list(DocumentChunk.objects.filter(source=self.source).values_list('text', flat=True)),
                         ['abcdefghij', 'ijklmno'])
        self.assertTrue(all(chunk.pk is not None and chunk.page_number == 2 for chunk in chunks))
        self.assertEqual(chunks[0].metadata['source']['id'], str(self.source.pk))

    def test_reprocess_same_source_replaces_instead_of_appending(self):
        """Verify reprocess same source replaces instead of appending."""
        raw = content('abcdefghijklmno', source=self.source)
        first = store_chunks(self.source, raw, config=self.config)
        second = store_chunks(self.source, raw, config=self.config)
        self.assertEqual(DocumentChunk.objects.filter(source=self.source).count(), 2)
        self.assertEqual([chunk.text for chunk in first], [chunk.text for chunk in second])
        self.assertNotEqual([chunk.pk for chunk in first], [chunk.pk for chunk in second])
        shorter = store_chunks(self.source, content('New text', source=self.source), config=self.config)
        self.assertEqual(len(shorter), 1)
        self.assertEqual(DocumentChunk.objects.filter(source=self.source).count(), 1)
        self.assertEqual(shorter[0].chunk_index, 0)

    def test_other_source_rows_preserved_and_same_index_allowed(self):
        """Verify other source rows preserved and same index allowed."""
        other = KnowledgeSource.objects.create(title='Other', source_type='WEBSITE', source_url='https://example.org')
        existing = DocumentChunk.objects.create(source=other, chunk_index=0, text='Other text')
        store_chunks(self.source, content('Source text', source=self.source))
        existing.refresh_from_db()
        self.assertEqual(existing.text, 'Other text')
        self.assertEqual(DocumentChunk.objects.count(), 2)

    def test_database_uniqueness_still_enforced(self):
        """Verify database uniqueness still enforced."""
        store_chunks(self.source, content('Source text', source=self.source))
        with self.assertRaises(IntegrityError), transaction.atomic():
            DocumentChunk.objects.create(source=self.source, chunk_index=0, text='Duplicate')
        self.assertEqual(DocumentChunk.objects.filter(source=self.source).count(), 1)

    def test_failed_write_restores_old_rows_and_returns_safe_error(self):
        """Verify failed write restores old rows and returns safe error."""
        old = store_chunks(self.source, content('Old text', source=self.source))[0]
        with patch('knowledge.chunk_storage.DocumentChunk.objects.bulk_create', side_effect=DatabaseError('secret path')):
            with self.assertRaises(ChunkingError) as caught:
                store_chunks(self.source, content('New text', source=self.source))
        self.assertEqual(caught.exception.code, 'STORAGE_FAILED')
        self.assertNotIn('secret', str(caught.exception))
        old.refresh_from_db()
        self.assertEqual(old.text, 'Old text')
        self.assertEqual(DocumentChunk.objects.filter(source=self.source).count(), 1)

    def test_empty_result_keeps_old_chunks(self):
        """Verify empty result keeps old chunks."""
        old = store_chunks(self.source, content('Old text', source=self.source))[0]
        with self.assertRaises(ChunkingError):
            store_chunks(self.source, content('  \n', source=self.source))
        self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())

    def test_mismatched_missing_or_changed_source_cannot_replace_chunks(self):
        """Verify mismatched missing or changed source cannot replace chunks."""
        raw = content('Source text', source=self.source)
        old = store_chunks(self.source, raw)[0]
        with self.assertRaises(ChunkingError):
            store_chunks(self.source, replace(raw, source_id=str(uuid.uuid4())))
        stale = replace(raw, title='Stale title')
        with self.assertRaises(ChunkingError):
            store_chunks(self.source, stale)
        self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())
        KnowledgeSource.objects.filter(pk=self.source.pk).update(title='Changed in database')
        with self.assertRaises(ChunkingError) as caught:
            store_chunks(self.source, raw)
        self.assertEqual(caught.exception.code, 'SOURCE_MISMATCH')
        self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())
        missing = KnowledgeSource(title='Missing', source_type='PDF', file='missing.pdf')
        with self.assertRaises(ChunkingError) as caught:
            store_chunks(missing, content('Text', source=missing))
        self.assertEqual(caught.exception.code, 'SOURCE_NOT_FOUND')

    def test_indexed_or_pending_deletion_source_cannot_replace_chunks(self):
        """Verify indexed or pending deletion source cannot replace chunks."""
        raw = content('Source text', source=self.source)
        old = store_chunks(self.source, raw)[0]
        for status in ('INDEXED', 'PENDING_DELETION'):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(status=status)
            with self.assertRaises(ChunkingError) as caught:
                store_chunks(self.source, raw)
            self.assertEqual(caught.exception.code, 'SOURCE_STATE')
            self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())

    def test_source_status_timestamps_metadata_and_file_unchanged(self):
        """Verify source status timestamps metadata and file unchanged."""
        before = KnowledgeSource.objects.values().get(pk=self.source.pk)
        store_chunks(self.source, content('Source text', source=self.source))
        self.assertEqual(KnowledgeSource.objects.values().get(pk=self.source.pk), before)
        chunk = DocumentChunk.objects.get(source=self.source)
        self.assertIsNone(chunk.embedding)
        self.assertEqual(chunk.embedding_model, '')

    def test_replacing_cited_chunk_preserves_history_and_snapshots(self):
        """Verify replacing cited chunk preserves history and snapshots."""
        old = store_chunks(self.source, content('Old text', source=self.source))[0]
        user = get_user_model().objects.create_user('chunk-test@example.org')
        conversation = Conversation.objects.create(owner=user, title_ciphertext=b'opaque-test-title')
        message = Message.objects.create(conversation=conversation, sequence=0, role='ASSISTANT',
                                         tier='TIER_1', content_ciphertext=b'opaque-test-content')
        citation = Citation.objects.create(message=message, source=self.source, chunk=old,
            source_identifier_snapshot=self.source.pk, source_title_snapshot=self.source.title,
            source_type_snapshot='PDF', page_number_snapshot=2, position=0)
        store_chunks(self.source, content('New text', source=self.source))
        citation.refresh_from_db()
        self.assertIsNone(citation.chunk_id)
        self.assertEqual(citation.source_id, self.source.pk)
        self.assertEqual(citation.source_title_snapshot, 'Scala lecture')
        self.assertEqual(citation.page_number_snapshot, 2)
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())
