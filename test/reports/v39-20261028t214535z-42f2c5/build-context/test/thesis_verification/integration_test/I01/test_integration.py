"""Thesis case I01: actual assertions moved from test.fixtures.integration."""
from test.thesis_verification.shared.extra.test_integration import *  # noqa: F401,F403
from test.thesis_verification.shared.extra.test_integration import IngestionRetrievalTests as _IngestionRetrievalTestsFixture


class IngestionRetrievalTests(_IngestionRetrievalTestsFixture):
    def test_uploaded_pdf_is_extracted_indexed_and_found_by_real_pgvector(self):
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            admin = get_user_model().objects.create_user('ingestion39@example.invalid', is_staff=True)
            client = APIClient(enforce_csrf_checks=True)
            client.force_login(admin)
            token = client.get('/api/auth/csrf/').json()['csrfToken']
            content = 'Scala recursion solves a problem by calling the same function on a smaller input.'
            response = client.post('/api/knowledge/sources/upload/', {
                'file': SimpleUploadedFile('recursion39.pdf', pdf_bytes([content])),
            }, format='multipart', HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 201)
            source = KnowledgeSource.objects.get(pk=response.json()['id'])
            self.assertEqual(source.status, 'QUEUED')
            embedding = provider()
            outcome = IngestionWorker(provider=embedding).run()
            self.assertEqual((outcome.indexed, outcome.failed), (1, 0))
            source.refresh_from_db()
            self.assertEqual(source.status, 'INDEXED')
            chunk = source.chunks.get()
            self.assertIn(content, chunk.text)
            self.assertEqual(chunk.page_number, 1)
            result = retrieve('What is recursion in Scala?', provider=embedding)
            self.assertTrue(result.results)
            self.assertEqual(result.results[0].chunk_id, chunk.pk)
