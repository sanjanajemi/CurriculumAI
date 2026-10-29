"""Archival is owner-only list membership, never a rewrite of encrypted history."""
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from knowledge.models import KnowledgeSource
from chat import services
from chat.models import Citation, Conversation, Message


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode())
class ConversationArchivingTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user('archive-owner@example.com')
        self.other = get_user_model().objects.create_user('archive-other@example.com')
        self.chat = services.create_conversation(self.owner)
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        self.path = f'/api/chat/conversations/{self.chat.pk}/'

    def post(self, action, data=None):
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        return self.client.post(self.path + action + '/', data or {}, format='json', HTTP_X_CSRFTOKEN=token)

    def test_archive_restore_preserve_every_message_citation_and_activity_timestamp(self):
        services.append_student_message(self.owner, self.chat.pk, 'Synthetic Scala question')
        answer = services.append_assistant_message(self.owner, self.chat.pk, 'Synthetic answer [S1]', tier=Message.Tier.TIER_1)
        source = KnowledgeSource.objects.create(title='Synthetic notes', source_type='PDF', file='knowledge_sources/synthetic.pdf', original_filename='synthetic.pdf')
        Citation.objects.create(message=answer, source=source, position=1, source_identifier_snapshot=source.pk, source_title_snapshot=source.title, source_type_snapshot='PDF')
        self.chat.refresh_from_db()
        original = (bytes(self.chat.title_ciphertext), self.chat.created_at, self.chat.updated_at, self.chat.title_is_manual)
        messages = list(self.chat.messages.values())
        citations = list(Citation.objects.values())
        for action in ('archive', 'archive', 'restore', 'restore'):
            response = self.post(action)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['archived_at'] is not None, action == 'archive')
            self.chat.refresh_from_db()
            self.assertEqual(original, (bytes(self.chat.title_ciphertext), self.chat.created_at, self.chat.updated_at, self.chat.title_is_manual))
            self.assertEqual(messages, list(self.chat.messages.values()))
            self.assertEqual(citations, list(Citation.objects.values()))
            history = self.client.get(self.path + 'messages/').json()['results']
            self.assertEqual([item['sequence'] for item in history], [0, 1])
            self.assertEqual(history[1]['content'], 'Synthetic answer [S1]')
            self.assertEqual(history[1]['citations'][0]['source_title_snapshot'], source.title)

    def test_scoped_lists_pagination_and_session_persistence(self):
        self.post('archive')
        archived_at = Conversation.objects.get(pk=self.chat.pk).archived_at
        self.post('archive')
        self.assertEqual(Conversation.objects.get(pk=self.chat.pk).archived_at, archived_at)
        active = services.create_conversation(self.owner)
        foreign = services.create_conversation(self.other)
        services.set_conversation_archived(self.other, foreign.pk, archived=True)
        self.client.logout()
        self.client.force_login(self.owner)
        with patch('chat.views.ChatPagination.page_size', 1):
            for query in ('', '?archived=false'):
                result = self.client.get('/api/chat/conversations/' + query).json()
                self.assertEqual([item['id'] for item in result['results']], [str(active.pk)])
                self.assertEqual(result['count'], 1)
            result = self.client.get('/api/chat/conversations/?archived=true').json()
            self.assertEqual([item['id'] for item in result['results']], [str(self.chat.pk)])
            self.assertEqual(result['count'], 1)
            second = services.create_conversation(self.owner)
            services.set_conversation_archived(self.owner, second.pk, archived=True)
            first = self.client.get('/api/chat/conversations/?archived=true').json()
            self.assertIn('archived=true', first['next'])
            second_page = self.client.get('/api/chat/conversations/?archived=true&page=2').json()
            self.assertEqual([item['id'] for item in first['results'] + second_page['results']], [str(second.pk), str(self.chat.pk)])

    def test_archived_chat_can_be_renamed_and_deleted_with_existing_confirmation(self):
        self.post('archive')
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        services.append_student_message(self.owner, self.chat.pk, 'Synthetic text')
        response = self.client.patch(self.path, {'title': 'Renamed'}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()['archived_at'])
        denied = self.client.delete(self.path, {'confirm': False}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(denied.status_code, 400)
        result = self.client.delete(self.path, {'confirm': True}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(result.status_code, 204)
        self.assertFalse(Conversation.objects.filter(pk=self.chat.pk).exists())
        self.assertFalse(Message.objects.filter(conversation_id=self.chat.pk).exists())

    def test_foreign_missing_guest_admin_and_disabled_access_denied(self):
        for action in ('archive', 'restore'):
            for user in (None, self.other, get_user_model().objects.create_user(f'{action}-admin@example.com', is_staff=True), get_user_model().objects.create_user(f'{action}-disabled@example.com', is_active=False)):
                self.client.logout()
                if user:
                    self.client.force_login(user)
                self.assertEqual(self.post(action).status_code, 404 if user == self.other else 403)
            self.client.force_login(self.owner)
            original = self.path
            self.path = f'/api/chat/conversations/{uuid.uuid4()}/'
            self.assertEqual(self.post(action).status_code, 404)
            self.path = original
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.archived_at)

    def test_csrf_strict_inputs_and_safe_failure(self):
        for action in ('archive', 'restore'):
            self.assertEqual(self.client.post(self.path + action + '/', {}, format='json').status_code, 403)
            self.assertEqual(self.post(action, {'owner': self.other.pk}).status_code, 400)
        self.assertEqual(self.client.get('/api/chat/conversations/?archived=invalid').status_code, 400)
        with patch('chat.services.set_conversation_archived', side_effect=RuntimeError('private detail')):
            response = self.post('archive')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private detail', str(response.content))


class ArchiveMigrationTests(TransactionTestCase):
    def test_preexisting_conversation_migrates_as_active_without_ciphertext_changes(self):
        """Exercise the real additive migration in the disposable test database only."""
        executor = MigrationExecutor(connection)
        final_targets = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate([('chat', '0003_conversation_manual_title')])
            old = executor.loader.project_state([('chat', '0003_conversation_manual_title')]).apps.get_model('chat', 'Conversation')
            owner = get_user_model().objects.create_user('migration-owner@example.com')
            existing = old.objects.create(owner_id=owner.pk, title_ciphertext=b'opaque-existing-title')
            MigrationExecutor(connection).migrate(final_targets)
            current = Conversation.objects.get(pk=existing.pk)
            self.assertIsNone(current.archived_at)
            self.assertEqual(bytes(current.title_ciphertext), b'opaque-existing-title')
        finally:
            MigrationExecutor(connection).migrate(final_targets)
