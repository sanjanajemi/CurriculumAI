"""Thesis case I04: actual assertions moved from test.backend.chat.test_storage."""
from test.thesis_verification.shared.chat.test_storage import *  # noqa: F401,F403
from test.thesis_verification.shared.chat.test_storage import ConversationStorageTests as _ConversationStorageTestsFixture


class ConversationStorageTests(_ConversationStorageTestsFixture):
    #Final — Chapter 5 §5.7: ownership is checked before decryption
    def test_unauthorized_access_never_attempts_decryption(self):
        with patch('chat.serializers.conversation_title', side_effect=AssertionError('Unauthorized decrypt')):
            self.assertEqual(self.client.get(self.detail(self.other_chat)).status_code, 404)
        with patch('chat.serializers.message_content', side_effect=AssertionError('Unauthorized decrypt')):
            self.assertEqual(self.client.get(self.detail(self.other_chat) + 'messages/').status_code, 404)

    def test_direct_postgresql_ciphertext_has_no_title_message_or_key_plaintext(self):
        title = 'Private pattern matching revision'
        question = 'Explain extractors and pattern matching in Scala.'
        answer = 'An extractor provides an unapply method.'
        self.add_student(question)
        self.add_assistant(answer)
        services.rename_conversation(self.owner, self.conversation.pk, title)
        with connection.cursor() as cursor:
            cursor.execute('SELECT title_ciphertext FROM chat_conversation WHERE id = %s', [self.conversation.pk])
            stored_title = bytes(cursor.fetchone()[0])
            cursor.execute('SELECT sequence, role, content_ciphertext FROM chat_message WHERE conversation_id = %s ORDER BY sequence', [self.conversation.pk])
            stored_messages = cursor.fetchall()
        for ciphertext in [stored_title] + [bytes(row[2]) for row in stored_messages]:
            for secret in (title, question, answer, settings.CHAT_ENCRYPTION_KEY):
                self.assertNotIn(secret.encode(), ciphertext)
        self.conversation.refresh_from_db()
        self.assertEqual(decrypt_text(stored_title, context=title_context(self.conversation)), title)
        for row, message in zip(stored_messages, self.conversation.messages.all()):
            self.assertEqual(decrypt_text(row[2], context=message_context(message)), question if row[1] == 'STUDENT' else answer)
        response = self.client.get(self.detail() + 'messages/')
        self.assertNotIn(settings.CHAT_ENCRYPTION_KEY, response.content.decode())
        self.assertNotIn('ciphertext', response.content.decode())

    def test_ciphertext_cannot_be_copied_to_another_chat_message_or_title(self):
        first = self.add_student('First secret question')
        second = self.add_student('Second secret question')
        Message.objects.filter(pk=second.pk).update(content_ciphertext=first.content_ciphertext)
        second.refresh_from_db()
        with self.assertRaises(ChatEncryptionError):
            message_content(second)
        Conversation.objects.filter(pk=self.other_chat.pk).update(title_ciphertext=self.conversation.title_ciphertext)
        self.other_chat.refresh_from_db()
        with self.assertRaises(ChatEncryptionError):
            conversation_title(self.other_chat)
