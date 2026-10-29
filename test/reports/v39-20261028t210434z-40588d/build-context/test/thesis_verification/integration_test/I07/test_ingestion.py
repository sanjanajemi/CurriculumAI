"""Thesis case I07: actual assertions moved from test.backend.knowledge.test_ingestion."""
from test.thesis_verification.shared.knowledge.test_ingestion import *  # noqa: F401,F403
from test.thesis_verification.shared.knowledge.test_ingestion import IngestionCommitTests as _IngestionCommitTestsFixture


class IngestionCommitTests(_IngestionCommitTestsFixture):
    #Final — Chapter 5 §5.3: stage commits are observable while competing ingestion is denied
    def test_stages_are_committed_visible_to_another_session_and_second_worker_is_denied(self):
        for index in range(2):
            source = KnowledgeSource.objects.create(title=f'Ingestion fixture {index}', source_type='WEBSITE',
                                                    source_url='https://example.org/scala')
            self.source_ids.append(source.pk)
        seen = []
        denied = []

        def competing_worker():
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            try:
                IngestionWorker(provider=provider()).run()
                return 'UNEXPECTED_SUCCESS'
            except QueueError as error:
                return error.code
            finally:
                connections['default'].close()

        def progress(pk, stage, status):
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            with self.observer.cursor() as cursor:
                cursor.execute('SELECT status, current_stage FROM knowledge_knowledgesource WHERE id = %s', [pk])
                seen.append((pk, cursor.fetchone(), status, stage))
            if not denied:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    denied.append(executor.submit(competing_worker).result(timeout=10))

        def extract(source):
            """Inject a controlled callback for the stages are committed visible to another
            session and second worker is denied scenario.
            """
            return ExtractedContent(source_id=str(source.pk), source_type=source.source_type,
                title=source.title, original_filename='', source_url=source.source_url,
                segments=(ExtractedSegment('Scala values', locator='Page'),))

        with patch('knowledge.ingestion.extract_source', side_effect=extract), \
                patch('knowledge.embeddings.openai_provider.OpenAI', side_effect=AssertionError('No real calls')):
            result = IngestionWorker(provider=provider(), on_progress=progress).run()
        self.assertEqual((result.indexed, result.failed), (2, 0))
        self.assertEqual(denied, ['BUSY'])
        self.assertEqual(len(seen), 20)
        for pk, actual, status, stage in seen:
            self.assertEqual(actual, (status, stage))
        self.assertEqual(KnowledgeSource.objects.filter(pk__in=self.source_ids, status='INDEXED').count(), 2)
