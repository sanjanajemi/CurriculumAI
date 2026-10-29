"""Thesis case E07: actual assertions moved from test.backend.chat.test_storage."""
from test.thesis_verification.shared.chat.test_storage import *  # noqa: F401,F403
from test.thesis_verification.shared.chat.test_storage import ConversationStorageTests as _ConversationStorageTestsFixture


class ConversationStorageTests(_ConversationStorageTestsFixture):
    def test_staff_superusers_and_disabled_accounts_denied_even_owned_records(self):
        for user in (self.staff, self.admin, self.super_only, self.disabled):
            client = APIClient(enforce_csrf_checks=True)
            client.force_login(user)
            self.assertEqual(client.get('/api/chat/conversations/').status_code, 403)
            self.assertEqual(client.get(self.detail()).status_code, 403)
            self.assertEqual(self.mutate('/api/chat/conversations/', client=client).status_code, 403)
            self.assertEqual(self.mutate(self.detail(), {'confirm': True}, method='delete', client=client).status_code, 403)
            self.assertFalse(conversations_for_user(user).exists())
            owned = Conversation(owner=user)
            owned.title_ciphertext = encrypt_text('Restricted record', context=title_context(owned))
            owned.save()
            self.assertEqual(client.get(self.detail(owned)).status_code, 403)
        self.assertTrue(Conversation.objects.filter(pk=self.conversation.pk).exists())

    def test_csrf_and_cross_origin_required_for_mutations(self):
        self.assertEqual(self.client.post('/api/chat/conversations/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(self.detail() + 'messages/', {'content': 'Question'}, format='json').status_code, 403)
        self.assertEqual(self.client.patch(self.detail(), {'title': 'Title'}, format='json').status_code, 403)
        self.assertEqual(self.client.delete(self.detail(), {'confirm': True}, format='json').status_code, 403)
        response = self.mutate('/api/chat/conversations/', HTTP_ORIGIN='https://foreign.example')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Conversation.objects.count(), 2)
