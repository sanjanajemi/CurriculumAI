"""Thesis case I02: actual assertions moved from test.backend.qa.test_ingestion_answer_integration."""
from test.thesis_verification.shared.qa.test_ingestion_answer_integration import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_ingestion_answer_integration import IngestionAnswerIntegrationTests as _IngestionAnswerIntegrationTestsFixture


class IngestionAnswerIntegrationTests(_IngestionAnswerIntegrationTestsFixture):
    #Final — Chapter 5 §5.9: uploaded material passes through real ingestion, retrieval and encrypted answer persistence
    def test_uploaded_pdf_becomes_retrievable_and_saves_one_validated_encrypted_answer(self):
        administrator = APIClient(enforce_csrf_checks=True)
        administrator.force_login(self.administrator)
        token = administrator.get('/api/auth/csrf/').json()['csrfToken']
        response = administrator.post('/api/knowledge/sources/upload/', {
            'file': SimpleUploadedFile('bridge.pdf', pdf_bytes([TEXT])),
            'title': 'Synthetic integration lecture',
        }, format='multipart', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 201)
        source = KnowledgeSource.objects.get(pk=response.json()['id'])
        self.assertEqual(source.status, 'QUEUED')
        self.assertFalse(source.chunks.exists())
        self.assertTrue(source.file.storage.exists(source.file.name))

        # No source/chunk/vector rows are fabricated for retrieval: the worker
        # must extract this uploaded PDF and publish its own verified vectors.
        result = IngestionWorker(provider=self.embedding).run()
        self.assertEqual((result.indexed, result.failed), (1, 0))
        source.refresh_from_db()
        self.assertEqual(source.status, 'INDEXED')
        chunk = source.chunks.get()
        self.assertIn(TEXT, chunk.text)
        self.assertEqual(len(chunk.embedding), 1536)

        student = APIClient(enforce_csrf_checks=True)
        student.force_login(self.student)
        token = student.get('/api/auth/csrf/').json()['csrfToken']
        created = student.post('/api/chat/conversations/', {}, format='json',
                               HTTP_X_CSRFTOKEN=token)
        self.assertEqual(created.status_code, 201)
        conversation = Conversation.objects.get(pk=created.json()['id'])

        def injected_providers(**kwargs):
            return answer_question(**kwargs, embedding_provider=self.embedding,
                                   tier1_provider=self.grounded, tier2_provider=self.external)

        # Inject only provider boundaries; retrieval, validation, ownership,
        # encryption and citation writes retain their implemented behaviour.
        with patch('qa.views.answer_question', side_effect=injected_providers):
            response = student.post('/api/qa/answer/', {
                'question': QUESTION, 'conversation_id': str(conversation.pk),
            }, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body['tier'], 'TIER_1')
        self.assertEqual(len(body['citations']), 1)
        self.assertEqual(body['citations'][0]['marker'], '[S1]')
        self.grounded.generate.assert_called_once()
        self.external.generate.assert_not_called()
        self.assertEqual(self.embedding.embed_batch.call_count, 2)
        supplied = json.loads(self.grounded.generate.call_args.args[0].input)
        self.assertEqual(supplied['evidence'][0]['text'], chunk.text)

        messages = list(conversation.messages.select_related('conversation').order_by('sequence'))
        self.assertEqual(len(messages), 2)
        self.assertEqual(message_content(messages[0]), QUESTION)
        self.assertEqual(message_content(messages[1]), body['answer'])
        self.assertNotIn(QUESTION.encode(), bytes(messages[0].content_ciphertext))
        self.assertNotIn(body['answer'].encode(), bytes(messages[1].content_ciphertext))
        citation = messages[1].citations.get()
        self.assertEqual((citation.source_id, citation.chunk_id), (source.pk, chunk.pk))
        self.assertEqual(citation.page_number_snapshot, chunk.page_number)
        self.assertEqual(Citation.objects.count(), 1)
