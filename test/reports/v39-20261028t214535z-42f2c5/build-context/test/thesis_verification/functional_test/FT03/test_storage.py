"""Thesis case FT03: actual assertions moved from test.backend.chat.test_storage."""
from test.thesis_verification.shared.chat.test_storage import *  # noqa: F401,F403
from test.thesis_verification.shared.chat.test_storage import ConversationStorageTests as _ConversationStorageTestsFixture


class ConversationStorageTests(_ConversationStorageTestsFixture):
    def test_later_question_keeps_first_title_and_sequence_order(self):
        first = self.add_student()
        self.add_assistant()
        self.add_student('Can you explain that more simply?')
        self.conversation.refresh_from_db()
        self.assertEqual(conversation_title(self.conversation), services.automatic_title(message_content(first)))
        response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([m['sequence'] for m in response.json()['results']], [0, 1, 2])
        self.assertEqual([m['role'] for m in response.json()['results']], ['STUDENT', 'ASSISTANT', 'STUDENT'])

    def test_rename_after_first_question_encrypts_title_and_keeps_messages(self):
        message = self.add_student()
        response = self.mutate(self.detail(), {'title': '  Pattern Matching Revision  '}, method='patch')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['title'], 'Pattern Matching Revision')
        self.conversation.refresh_from_db()
        self.assertNotIn(b'Pattern Matching Revision', bytes(self.conversation.title_ciphertext))
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())

    def test_foreign_and_unknown_chat_are_404_for_every_owner_operation(self):
        for path in (self.detail(self.other_chat), f'/api/chat/conversations/{uuid.uuid4()}/'):
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.get(path + 'messages/').status_code, 404)
            self.assertEqual(self.mutate(path, {'title': 'Stolen'}, method='patch').status_code, 404)
            self.assertEqual(self.mutate(path, {'confirm': True}, method='delete').status_code, 404)
            self.assertEqual(self.mutate(path + 'messages/', {'content': 'Stolen'}).status_code, 404)
        self.assertTrue(Conversation.objects.filter(pk=self.other_chat.pk).exists())

    def test_chat_deletion_requires_confirmation_and_cascades_only_owned_history(self):
        self.add_student()
        assistant = self.add_assistant()
        source = KnowledgeSource.objects.create(title='Patterns', source_type='PDF', file='knowledge_sources/patterns.pdf')
        Citation.objects.create(message=assistant, source=source, position=0,
                                source_identifier_snapshot=source.pk, source_title_snapshot='Patterns', source_type_snapshot='PDF')
        for data in ({}, {'confirm': False}):
            self.assertEqual(self.mutate(self.detail(), data, method='delete').status_code, 400)
            self.assertTrue(Conversation.objects.filter(pk=self.conversation.pk).exists())
        response = self.mutate(self.detail(), {'confirm': True}, method='delete')
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Conversation.objects.filter(pk=self.conversation.pk).exists())
        self.assertFalse(Message.objects.filter(conversation_id=self.conversation.pk).exists())
        self.assertFalse(Citation.objects.exists())
        self.assertTrue(Conversation.objects.filter(pk=self.other_chat.pk).exists())
        self.assertTrue(KnowledgeSource.objects.filter(pk=source.pk).exists())

    def test_reopen_after_logout_and_login_restores_decrypted_history(self):
        content = 'Follow-up context must survive logout.'
        self.add_student(content)
        self.assertEqual(self.mutate('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get(self.detail()).status_code, 403)
        response = self.mutate('/api/auth/login/', {'email': self.owner.email, 'password': self.password})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(response.json()['results'][0]['content'], content)
