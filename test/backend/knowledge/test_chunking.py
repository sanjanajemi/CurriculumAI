"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.knowledge.test_chunking import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_chunking import CleaningTests as _CleaningTestsFixture
from test.thesis_verification.shared.knowledge.test_chunking import ChunkingTests as _ChunkingTestsFixture
from test.thesis_verification.shared.knowledge.test_chunking import ChunkStorageTests as _ChunkStorageTestsFixture


class CleaningTests(_CleaningTestsFixture):
    def test_prose_whitespace_and_repeated_blank_lines(self):
        self.assertEqual(clean_text(' One   two\u00a0three  \r\n\r\n\r\nNext\rline '),
                         'One two three\n\nNext\nline')

    def test_control_noise_and_line_separators(self):
        self.assertEqual(clean_text('\ufeffA\x00B\x7f\x0cC\u2028D'), 'AB\nC\nD')
        self.assertEqual(clean_text(''), '')
        self.assertEqual(clean_text(' \r\n\x00\ufeff'.replace('\ufeff', '')), '')

    def test_scala_indentation_operators_comments_and_strings_preserved(self):
        code = 'def twice(x: Int) =\n  val label = "a  b"\n  // keep: < > ++ :: && ||\n  x * 2 => x != 0'
        self.assertEqual(clean_text(code), code)
        self.assertEqual(clean_text('val table = "x\\ty"\t// table'), 'val table = "x\\ty"\t// table')

    def test_multiline_strings_and_fences_preserve_blank_lines(self):
        code = 'val text = """first\n\n\nlast"""\n  println(text)'
        self.assertEqual(clean_text(code), code)
        raw_literal = '"""first\n\n\nlast"""'
        self.assertEqual(clean_text(raw_literal), raw_literal)
        fence = '```scala\nval x = 1\n\n\nprintln(x)\n```'
        self.assertEqual(clean_text(fence), fence)

    def test_inline_code_quoted_spaces_and_unicode_punctuation(self):
        text = 'Use   `a  +  b`   with "two  spaces". Keep “quotes”, λ and +/-.'
        self.assertEqual(clean_text(text), 'Use `a  +  b` with "two  spaces". Keep “quotes”, λ and +/-.')

    def test_explicit_spacing_preservation_and_idempotence(self):
        self.assertEqual(clean_text('some   words', preserve_spacing=True), 'some   words')
        for text in ('A   B\n\n\nC', '  println("a  b")', 'val x = 1\r\n  x + 2'):
            cleaned = clean_text(text)
            self.assertEqual(clean_text(cleaned), cleaned)


class ChunkingTests(_ChunkingTestsFixture):
    def test_initial_config_and_invalid_configurations(self):
        self.assertEqual((DEFAULT_CHUNKING_CONFIG.size_chars, DEFAULT_CHUNKING_CONFIG.overlap_chars), (1200, 200))
        for size, overlap in ((0, 0), (-1, 0), (5, 5), (5, 6), (5, -1), (True, 0), (5, 1.5)):
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                ChunkingConfig(size_chars=size, overlap_chars=overlap)
        with self.assertRaises(ChunkingError):
            build_chunks(content('Text'), config={'size': 10})

    def test_chunk_location_offsets_match_cleaned_segment_slices(self):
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
        config = ChunkingConfig(size_chars=12, overlap_chars=2)
        chunks = build_chunks(content('abcde\nfg hij klm nop'), config=config)
        self.assertEqual(chunks[0].text, 'abcde\nfg ')
        self.assertTrue(all(len(chunk.text) <= 12 for chunk in chunks))
        for first, second in zip(chunks, chunks[1:]):
            self.assertEqual(first.text[-2:], second.text[:2])

    def test_page_and_slide_boundaries_never_mix(self):
        for field, source_type in (('page_number', 'PDF'), ('slide_number', 'PPTX')):
            segments = [ExtractedSegment('First', locator='One', **{field: 1}),
                        ExtractedSegment('', **{field: 2}),
                        ExtractedSegment('Third', locator='Three', **{field: 3})]
            chunks = build_chunks(content(*segments, source_type=source_type))
            self.assertEqual([getattr(chunk, field) for chunk in chunks], [1, 3])
            self.assertEqual([chunk.text for chunk in chunks], ['First', 'Third'])
            self.assertEqual(chunks[1].metadata['locations'][0]['segment_index'], 2)

    def test_adjacent_segments_pack_with_all_locators_and_offsets(self):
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
        raw = content(ExtractedSegment('First', metadata={'section_heading': 'Values'}),
                      ExtractedSegment('Second', metadata={'section_heading': 'Patterns'}))
        self.assertEqual([chunk.text for chunk in build_chunks(raw)], ['First', 'Second'])

    def test_deterministic_output_without_mutating_extracted_content(self):
        raw = content(ExtractedSegment('One   two', metadata={'kind': 'paragraph'}))
        self.assertEqual(build_chunks(raw), build_chunks(raw))
        self.assertEqual(raw.segments[0].text, 'One   two')
        self.assertEqual(raw.segments[0].metadata, {'kind': 'paragraph'})

    def test_long_locator_label_is_bounded_full_location_remains(self):
        locator = 'Section ' + 'x' * 600
        chunk = build_chunks(content(ExtractedSegment('Text', locator=locator)))[0]
        self.assertEqual(len(chunk.locator), 512)
        self.assertEqual(chunk.metadata['locations'][0]['locator'], locator)

    def test_empty_and_invalid_content_handled(self):
        for raw in (content(), content('  \r\n\x00'), content('', '', '')):
            with self.assertRaises(ChunkingError) as caught:
                build_chunks(raw)
            self.assertEqual(caught.exception.code, 'EMPTY_TEXT')
        with self.assertRaises(ChunkingError):
            build_chunks(content(ExtractedSegment('Text', page_number=-1)))

    def test_safety_limits_and_high_overlap_terminate(self):
        with self.assertRaises(ChunkingError):
            build_chunks(content('abcdef'), config=ChunkingConfig(size_chars=5, overlap_chars=4, max_chunks=1))
        with self.assertRaises(ChunkingError):
            build_chunks(content('abcdef'), config=ChunkingConfig(max_input_characters=5))
        chunks = build_chunks(content('abcdefghijkl'), config=ChunkingConfig(size_chars=5, overlap_chars=4))
        self.assertEqual(len(chunks), 8)
        self.assertEqual(chunks[-1].text, 'hijkl')

    def test_real_phase8_parser_outputs_flow_into_cleaning_and_chunking(self):
        for kind, data in [('PDF', pdf_bytes(['Scala   values', 'val x = 1'])),
                           ('PPTX', pptx_bytes()), ('DOCX', docx_bytes())]:
            with self.subTest(kind=kind):
                extracted = extract_source(file_source(kind, data))
                chunks = build_chunks(extracted)
                self.assertTrue(chunks)
                self.assertTrue(all(chunk.source_id == extracted.source_id for chunk in chunks))
                self.assertTrue(all(chunk.metadata['extraction']['document_title'] for chunk in chunks))
                self.assertTrue(all(len(chunk.text) <= DEFAULT_CHUNKING_CONFIG.size_chars for chunk in chunks))


class ChunkStorageTests(_ChunkStorageTestsFixture):
    def test_create_chunks_in_order_with_metadata_and_source_lock(self):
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
        other = KnowledgeSource.objects.create(title='Other', source_type='WEBSITE', source_url='https://example.org')
        existing = DocumentChunk.objects.create(source=other, chunk_index=0, text='Other text')
        store_chunks(self.source, content('Source text', source=self.source))
        existing.refresh_from_db()
        self.assertEqual(existing.text, 'Other text')
        self.assertEqual(DocumentChunk.objects.count(), 2)

    def test_database_uniqueness_still_enforced(self):
        store_chunks(self.source, content('Source text', source=self.source))
        with self.assertRaises(IntegrityError), transaction.atomic():
            DocumentChunk.objects.create(source=self.source, chunk_index=0, text='Duplicate')
        self.assertEqual(DocumentChunk.objects.filter(source=self.source).count(), 1)

    def test_failed_write_restores_old_rows_and_returns_safe_error(self):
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
        old = store_chunks(self.source, content('Old text', source=self.source))[0]
        with self.assertRaises(ChunkingError):
            store_chunks(self.source, content('  \n', source=self.source))
        self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())

    def test_mismatched_missing_or_changed_source_cannot_replace_chunks(self):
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
        raw = content('Source text', source=self.source)
        old = store_chunks(self.source, raw)[0]
        for status in ('INDEXED', 'PENDING_DELETION'):
            KnowledgeSource.objects.filter(pk=self.source.pk).update(status=status)
            with self.assertRaises(ChunkingError) as caught:
                store_chunks(self.source, raw)
            self.assertEqual(caught.exception.code, 'SOURCE_STATE')
            self.assertTrue(DocumentChunk.objects.filter(pk=old.pk).exists())

    def test_source_status_timestamps_metadata_and_file_unchanged(self):
        before = KnowledgeSource.objects.values().get(pk=self.source.pk)
        store_chunks(self.source, content('Source text', source=self.source))
        self.assertEqual(KnowledgeSource.objects.values().get(pk=self.source.pk), before)
        chunk = DocumentChunk.objects.get(source=self.source)
        self.assertIsNone(chunk.embedding)
        self.assertEqual(chunk.embedding_model, '')

    def test_replacing_cited_chunk_preserves_history_and_snapshots(self):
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
