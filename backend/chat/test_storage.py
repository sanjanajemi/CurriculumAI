"""Regression tests for the chat backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

import uuid
from datetime import timedelta
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import OperationalError, connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from knowledge.models import KnowledgeSource
from . import services
from .encryption import (
    ChatEncryptionError, conversation_title, decrypt_text, encrypt_text,
    message_content, message_context, title_context,
)
from .models import Citation, Conversation, Message
from .selectors import conversations_for_user


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class ChatEncryptionTests(SimpleTestCase):
    """Regression scenarios for Chat Encryption Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_unicode_multiline_roundtrip_and_randomized_ciphertext(self):
        """Verify unicode multiline roundtrip and randomized ciphertext."""
        text = 'Scala: val π = 3.14\nDansk: æøå — 😀'
        first = encrypt_text(text, context='test:one')
        second = encrypt_text(text, context='test:one')
        self.assertNotEqual(first, second)
        self.assertNotIn(text.encode('utf-8'), first)
        self.assertEqual(decrypt_text(memoryview(first), context='test:one'), text)

    def test_tampered_malformed_and_plaintext_bytes_fail_closed(self):
        """Verify tampered malformed and plaintext bytes fail closed."""
        token = encrypt_text('Private course question', context='test:one')
        altered = bytearray(token)
        altered[len(altered) // 2] ^= 1
        for bad in (bytes(altered), b'', b'Plaintext legacy question', None, 'not-bytes'):
            with self.subTest(kind=type(bad).__name__):
                with self.assertRaises(ChatEncryptionError) as exc:
                    decrypt_text(bad, context='test:one')
                self.assertEqual(str(exc.exception), '')

    def test_wrong_record_context_is_rejected(self):
        """Verify wrong record context is rejected."""
        token = encrypt_text('Same key does not authorize a different row', context='row:one:title')
        for context in ('row:two:title', 'row:one:message'):
            with self.assertRaises(ChatEncryptionError):
                decrypt_text(token, context=context)

    def test_wrong_missing_or_invalid_key_never_returns_plaintext(self):
        """Verify wrong missing or invalid key never returns plaintext."""
        token = encrypt_text('Original question', context='test')
        for key in (Fernet.generate_key().decode('ascii'), '', 'invalid-key', None):
            with self.subTest(valid=bool(key)), override_settings(CHAT_ENCRYPTION_KEY=key):
                with self.assertRaises(ChatEncryptionError):
                    decrypt_text(token, context='test')
                if key in ('', 'invalid-key', None):
                    with self.assertRaises(ChatEncryptionError):
                        encrypt_text('No plaintext fallback', context='test')

    def test_unsupported_encrypted_payload_is_rejected(self):
        """Verify unsupported encrypted payload is rejected."""
        cipher = Fernet(settings.CHAT_ENCRYPTION_KEY)
        for payload in (b'not-json', b'[]', b'{"version":2,"context":"test","text":"hello"}',
                        b'{"version":1,"context":"test","text":42}'):
            with self.assertRaises(ChatEncryptionError):
                decrypt_text(cipher.encrypt(payload), context='test')

    def test_titles_are_deterministic_bounded_and_handle_symbol_questions(self):
        """Verify titles are deterministic bounded and handle symbol questions."""
        question = 'What is pattern matching in Scala?'
        self.assertEqual(services.automatic_title(question), 'What is pattern matching in Scala')
        self.assertEqual(services.automatic_title(question), services.automatic_title(question))
        self.assertLessEqual(len(services.automatic_title('concept ' * 80)), services.TITLE_LIMIT)
        self.assertEqual(services.automatic_title('???'), 'Question')


@override_settings(CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode('ascii'))
class ConversationStorageTests(TestCase):
    """Regression scenarios for Conversation Storage Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    password = 'Phase-Six-Orbit!Quartz-57'

    @classmethod
    def setUpTestData(cls):
        """Prepare isolated ConversationStorageTests fixtures for repeatable regression
        checks.
        """
        User = get_user_model()
        cls.owner = User.objects.create_user('owner@example.com', cls.password)
        cls.other = User.objects.create_user('other@example.com')
        cls.staff = User.objects.create_user('staff@example.com', is_staff=True)
        cls.admin = User.objects.create_superuser('admin@example.com')
        cls.super_only = User.objects.create_user('super@example.com', is_superuser=True)
        cls.disabled = User.objects.create_user('disabled@example.com', is_active=False)
        cls.conversation = services.create_conversation(cls.owner)
        cls.other_chat = services.create_conversation(cls.other)

    def setUp(self):
        """Prepare isolated ConversationStorageTests fixtures for repeatable regression
        checks.
        """
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.force_login(self.owner)

    def detail(self, conversation=None):
        """Read the fixture conversation through its owner-authorized API route."""
        return f'/api/chat/conversations/{(conversation or self.conversation).pk}/'

    def mutate(self, path, data=None, *, method='post', client=None, **headers):
        """Send a session/CSRF-aware API mutation with controlled fixture input."""
        client = client or self.client
        token = client.get('/api/auth/csrf/').json()['csrfToken']
        return getattr(client, method)(path, data or {}, format='json', HTTP_X_CSRFTOKEN=token, **headers)

    def add_student(self, content='Explain pattern matching in Scala.', conversation=None):
        """Append an encrypted fixture student turn through the chat service."""
        return services.append_student_message(self.owner, (conversation or self.conversation).pk, content)

    def add_assistant(self, content='Pattern matching compares values to patterns.'):
        """Append a trusted encrypted fixture assistant turn through the chat service."""
        return services.append_assistant_message(self.owner, self.conversation.pk, content, tier=Message.Tier.TIER_1)

    def test_new_chat_is_encrypted_default_and_response_contains_only_public_fields(self):
        """Verify new chat is encrypted default and response contains only public fields."""
        response = self.mutate('/api/chat/conversations/')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.json()), {'id', 'title', 'created_at', 'updated_at'})
        self.assertEqual(response.json()['title'], 'New chat')
        stored = Conversation.objects.get(pk=response.json()['id'])
        self.assertEqual(stored.owner_id, self.owner.pk)
        self.assertNotIn(b'New chat', bytes(stored.title_ciphertext))
        self.assertEqual(conversation_title(stored), 'New chat')
        self.assertFalse(stored.messages.exists())

    def test_student_post_persists_exact_multiline_text_and_names_first_question(self):
        """Verify student post persists exact multiline text and names first question."""
        content = 'What is pattern matching in Scala?\n  val π = 3.14 😀  '
        response = self.mutate(self.detail() + 'messages/', {'content': content})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['content'], content)
        self.assertEqual(response.json()['role'], 'STUDENT')
        self.assertEqual(response.json()['tier'], '')
        self.assertEqual(response.json()['sequence'], 0)
        self.assertEqual(response.json()['citations'], [])
        self.conversation.refresh_from_db()
        self.assertEqual(conversation_title(self.conversation), services.automatic_title(content))
        self.assertGreater(self.conversation.updated_at, self.conversation.created_at)
        self.assertNotIn(content.encode('utf-8'), bytes(self.conversation.messages.get().content_ciphertext))
        self.owner.refresh_from_db()
        self.assertIsNotNone(self.owner.last_activity_at)

    def test_later_question_keeps_first_title_and_sequence_order(self):
        """Verify later question keeps first title and sequence order."""
        first = self.add_student()
        self.add_assistant()
        self.add_student('Can you explain that more simply?')
        self.conversation.refresh_from_db()
        self.assertEqual(conversation_title(self.conversation), services.automatic_title(message_content(first)))
        response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([m['sequence'] for m in response.json()['results']], [0, 1, 2])
        self.assertEqual([m['role'] for m in response.json()['results']], ['STUDENT', 'ASSISTANT', 'STUDENT'])

    def test_manual_title_before_first_question_is_preserved_even_new_chat_literal(self):
        """Verify manual title before first question is preserved even new chat literal."""
        for title in ('My Scala revision', 'New chat'):
            conversation = services.create_conversation(self.owner)
            response = self.mutate(self.detail(conversation), {'title': title}, method='patch')
            self.assertEqual(response.status_code, 200)
            self.add_student('A different first question', conversation)
            conversation.refresh_from_db()
            self.assertTrue(conversation.title_is_manual)
            self.assertEqual(conversation_title(conversation), title)

    def test_rename_after_first_question_encrypts_title_and_keeps_messages(self):
        """Verify rename after first question encrypts title and keeps messages."""
        message = self.add_student()
        response = self.mutate(self.detail(), {'title': '  Pattern Matching Revision  '}, method='patch')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['title'], 'Pattern Matching Revision')
        self.conversation.refresh_from_db()
        self.assertNotIn(b'Pattern Matching Revision', bytes(self.conversation.title_ciphertext))
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())

    def test_input_validation_rejects_empty_large_invalid_unicode_and_forged_fields(self):
        """Verify input validation rejects empty large invalid unicode and forged fields."""
        for content in ('', ' \n\t ', 'x' * (services.MESSAGE_LIMIT + 1)):
            with self.subTest(length=len(content)):
                response = self.mutate(self.detail() + 'messages/', {'content': content})
                self.assertEqual(response.status_code, 400)
        token = self.client.get('/api/auth/csrf/').json()['csrfToken']
        response = self.client.post(self.detail() + 'messages/', data='{"content":"\\ud800"}',
                                    content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 400)
        for title in ('', '  \n ', 'x' * (services.TITLE_LIMIT + 1)):
            self.assertEqual(self.mutate(self.detail(), {'title': title}, method='patch').status_code, 400)
        for extra in ({'role': 'ASSISTANT'}, {'tier': 'TIER_1'}, {'owner': self.other.pk},
                      {'content_ciphertext': 'client-encryption'}, {'citations': []}, {'sequence': 19}):
            response = self.mutate(self.detail() + 'messages/', {'content': 'Question', **extra})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.mutate('/api/chat/conversations/', {'owner': self.other.pk}).status_code, 400)
        self.assertFalse(self.conversation.messages.exists())

    def test_boundaries_and_whitespace_preservation(self):
        """Verify boundaries and whitespace preservation."""
        content = 'x' * services.MESSAGE_LIMIT
        response = self.mutate(self.detail() + 'messages/', {'content': content})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['content'], content)
        response = self.mutate(self.detail(), {'title': 'y' * services.TITLE_LIMIT}, method='patch')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['title']), services.TITLE_LIMIT)

    def test_owner_list_excludes_other_chats_and_sorts_by_recent_updates(self):
        """Verify owner list excludes other chats and sorts by recent updates."""
        newer = services.create_conversation(self.owner)
        services.rename_conversation(self.owner, self.conversation.pk, 'Touched older chat')
        response = self.client.get('/api/chat/conversations/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 2)
        self.assertEqual([c['id'] for c in response.json()['results']], [str(self.conversation.pk), str(newer.pk)])
        self.assertNotIn(str(self.other_chat.pk), response.content.decode())

    def test_foreign_and_unknown_chat_are_404_for_every_owner_operation(self):
        """Verify foreign and unknown chat are 404 for every owner operation."""
        for path in (self.detail(self.other_chat), f'/api/chat/conversations/{uuid.uuid4()}/'):
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.get(path + 'messages/').status_code, 404)
            self.assertEqual(self.mutate(path, {'title': 'Stolen'}, method='patch').status_code, 404)
            self.assertEqual(self.mutate(path, {'confirm': True}, method='delete').status_code, 404)
            self.assertEqual(self.mutate(path + 'messages/', {'content': 'Stolen'}).status_code, 404)
        self.assertTrue(Conversation.objects.filter(pk=self.other_chat.pk).exists())

    def test_unauthorized_access_never_attempts_decryption(self):
        """Verify unauthorized access never attempts decryption."""
        with patch('chat.serializers.conversation_title', side_effect=AssertionError('Unauthorized decrypt')):
            self.assertEqual(self.client.get(self.detail(self.other_chat)).status_code, 404)
        with patch('chat.serializers.message_content', side_effect=AssertionError('Unauthorized decrypt')):
            self.assertEqual(self.client.get(self.detail(self.other_chat) + 'messages/').status_code, 404)

    def test_guest_requests_cannot_persist_history_or_create_accounts(self):
        """Verify guest requests cannot persist history or create accounts."""
        guest = APIClient(enforce_csrf_checks=True)
        before = (Conversation.objects.count(), Message.objects.count(), get_user_model().objects.count())
        self.assertEqual(guest.get('/api/chat/conversations/').status_code, 403)
        self.assertEqual(guest.get(self.detail()).status_code, 403)
        self.assertEqual(guest.get(self.detail() + 'messages/').status_code, 403)
        self.assertEqual(self.mutate('/api/chat/conversations/', client=guest).status_code, 403)
        self.assertEqual(self.mutate(self.detail() + 'messages/', {'content': 'Guest question'}, client=guest).status_code, 403)
        self.assertEqual(self.mutate(self.detail(), {'title': 'Guest title'}, method='patch', client=guest).status_code, 403)
        self.assertEqual(self.mutate(self.detail(), {'confirm': True}, method='delete', client=guest).status_code, 403)
        self.assertEqual(before, (Conversation.objects.count(), Message.objects.count(), get_user_model().objects.count()))

    def test_staff_superusers_and_disabled_accounts_denied_even_owned_records(self):
        """Verify staff superusers and disabled accounts denied even owned records."""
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

    def test_services_recheck_account_role_and_never_persist_guests(self):
        """Verify services recheck account role and never persist guests."""
        for user in (AnonymousUser(), self.staff, self.admin, self.disabled, self.super_only):
            with self.assertRaises(services.ChatAccessDenied):
                services.create_conversation(user)
        get_user_model().objects.filter(pk=self.owner.pk).update(is_staff=True)
        with self.assertRaises(services.ChatAccessDenied):
            services.append_student_message(self.owner, self.conversation.pk, 'Stale user object')
        self.assertFalse(self.conversation.messages.exists())

    def test_csrf_and_cross_origin_required_for_mutations(self):
        """Verify csrf and cross origin required for mutations."""
        self.assertEqual(self.client.post('/api/chat/conversations/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.post(self.detail() + 'messages/', {'content': 'Question'}, format='json').status_code, 403)
        self.assertEqual(self.client.patch(self.detail(), {'title': 'Title'}, format='json').status_code, 403)
        self.assertEqual(self.client.delete(self.detail(), {'confirm': True}, format='json').status_code, 403)
        response = self.mutate('/api/chat/conversations/', HTTP_ORIGIN='https://foreign.example')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Conversation.objects.count(), 2)

    def test_noncacheable_json_responses_and_unsupported_methods(self):
        """Verify noncacheable json responses and unsupported methods."""
        for path in ('/api/chat/conversations/', self.detail(), self.detail() + 'messages/'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
            self.assertTrue(response['Content-Type'].startswith('application/json'))
        self.assertEqual(self.mutate(self.detail(), {}, method='put').status_code, 405)
        self.assertEqual(self.mutate(self.detail(), {}).status_code, 405)

    def test_backend_assistant_storage_encrypts_both_tiers_and_rejects_bad_metadata(self):
        """Verify backend assistant storage encrypts both tiers and rejects bad metadata."""
        self.add_student()
        grounded = self.add_assistant()
        fallback = services.append_assistant_message(
            self.owner, self.conversation.pk, 'External answer', tier=Message.Tier.TIER_2,
            fallback_reason=Message.FallbackReason.EMPTY_CORPUS,
        )
        self.assertEqual(message_content(grounded), 'Pattern matching compares values to patterns.')
        self.assertEqual(message_content(fallback), 'External answer')
        for tier, reason in (('', ''), ('UNKNOWN', ''), ('TIER_1', 'EMPTY_CORPUS'), ('TIER_2', ''), ('TIER_2', 'BAD')):
            with self.assertRaises(services.InvalidChatInput):
                services.append_assistant_message(self.owner, self.conversation.pk, 'Invalid answer', tier=tier, fallback_reason=reason)
        self.assertEqual(self.conversation.messages.count(), 3)

    def test_citation_snapshots_reopen_after_source_deletion(self):
        """Verify citation snapshots reopen after source deletion."""
        message = self.add_assistant()
        source = KnowledgeSource.objects.create(title='Patterns', source_type='PDF', file='knowledge_sources/patterns.pdf')
        Citation.objects.create(message=message, source=source, position=0,
                                source_identifier_snapshot=source.pk, source_title_snapshot='Patterns',
                                source_type_snapshot='PDF', page_number_snapshot=4)
        response = self.client.get(self.detail() + 'messages/')
        self.assertTrue(response.json()['results'][0]['citations'][0]['source_available'])
        source.delete()
        response = self.client.get(self.detail() + 'messages/')
        citation = response.json()['results'][0]['citations'][0]
        self.assertFalse(citation['source_available'])
        self.assertEqual(citation['source_title_snapshot'], 'Patterns')
        self.assertEqual(citation['page_number_snapshot'], 4)
        self.assertEqual(response.json()['results'][0]['content'], message_content(message))

    def test_chat_deletion_requires_confirmation_and_cascades_only_owned_history(self):
        """Verify chat deletion requires confirmation and cascades only owned history."""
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

    def test_account_deletion_removes_encrypted_history_and_invalidates_session(self):
        """Verify account deletion removes encrypted history and invalidates session."""
        self.add_student()
        response = self.mutate('/api/auth/account/', {'confirm': True, 'current_password': self.password}, method='delete')
        self.assertEqual(response.status_code, 202)
        self.assertTrue(Conversation.objects.filter(owner_id=self.owner.pk).exists())
        self.assertEqual(self.client.get('/api/chat/conversations/').status_code, 200)
        from accounts.student_account import process_pending_account_deletions
        with patch('accounts.student_account.timezone.now', return_value=timezone.now() + timedelta(minutes=2, seconds=1)):
            self.assertEqual(process_pending_account_deletions(), (1, 0))
        self.assertFalse(Conversation.objects.filter(owner_id=self.owner.pk).exists())
        self.assertFalse(Message.objects.filter(conversation_id=self.conversation.pk).exists())
        self.assertTrue(Conversation.objects.filter(pk=self.other_chat.pk).exists())
        self.assertEqual(self.client.get('/api/chat/conversations/').status_code, 403)

    def test_reopen_after_logout_and_login_restores_decrypted_history(self):
        """Verify reopen after logout and login restores decrypted history."""
        content = 'Follow-up context must survive logout.'
        self.add_student(content)
        self.assertEqual(self.mutate('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get(self.detail()).status_code, 403)
        response = self.mutate('/api/auth/login/', {'email': self.owner.email, 'password': self.password})
        self.assertEqual(response.status_code, 200)
        response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(response.json()['results'][0]['content'], content)

    def test_direct_postgresql_ciphertext_has_no_title_message_or_key_plaintext(self):
        """Verify direct postgresql ciphertext has no title message or key plaintext."""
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

    def test_tampered_message_returns_safe_503_and_no_partial_history(self):
        """Verify tampered message returns safe 503 and no partial history."""
        self.add_student('First private question')
        message = self.add_assistant('Second private answer')
        Message.objects.filter(pk=message.pk).update(content_ciphertext=b'damaged-ciphertext')
        with self.assertLogs('chat.views', level='WARNING') as logs:
            response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {'detail': 'Conversation history is temporarily unavailable. Please try again later.'})
        for secret in ('First private question', 'Second private answer', 'damaged-ciphertext', settings.CHAT_ENCRYPTION_KEY):
            self.assertNotIn(secret, response.content.decode() + str(logs.output))

    def test_ciphertext_cannot_be_copied_to_another_chat_message_or_title(self):
        """Verify ciphertext cannot be copied to another chat message or title."""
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

    def test_missing_key_and_failed_auto_title_encryption_leave_no_partial_writes(self):
        """Verify missing key and failed auto title encryption leave no partial writes."""
        before = Conversation.objects.count()
        with override_settings(CHAT_ENCRYPTION_KEY=''), self.assertLogs('chat.views', level='WARNING'):
            response = self.mutate('/api/chat/conversations/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(Conversation.objects.count(), before)
        original_title = bytes(self.conversation.title_ciphertext)
        with patch('chat.services.encrypt_text', side_effect=[b'transient-ciphertext', ChatEncryptionError()]):
            with self.assertRaises(ChatEncryptionError):
                self.add_student('This insert must roll back')
        self.assertFalse(self.conversation.messages.exists())
        self.conversation.refresh_from_db()
        self.assertEqual(bytes(self.conversation.title_ciphertext), original_title)

    def test_message_append_locks_account_and_conversation_before_allocating_sequence(self):
        """Verify message append locks account and conversation before allocating sequence."""
        with CaptureQueriesContext(connection) as captured:
            self.add_student()
        locked_queries = [q['sql'] for q in captured if 'FOR UPDATE' in q['sql']]
        self.assertTrue(any('accounts_user' in q for q in locked_queries))
        self.assertTrue(any('chat_conversation' in q and 'FOR UPDATE OF' in q for q in locked_queries))
        self.add_assistant()
        self.add_student('Another question')
        self.assertEqual(list(self.conversation.messages.values_list('sequence', flat=True)), [0, 1, 2])

    def test_context_is_bounded_chronological_scoped_and_without_personal_identity(self):
        """Verify context is bounded chronological scoped and without personal identity."""
        for index in range(5):
            self.add_student(f'Question {index}')
        context = services.conversation_context(self.owner, self.conversation.pk, limit=3)
        self.assertEqual([turn['content'] for turn in context], ['Question 2', 'Question 3', 'Question 4'])
        self.assertEqual(set(context[0]), {'role', 'content', 'tier', 'fallback_reason'})
        self.assertNotIn(self.owner.email, str(context))
        from django.http import Http404
        with self.assertRaises(Http404):
            services.conversation_context(self.other, self.conversation.pk)
        for limit in (0, 101, True, '20'):
            with self.assertRaises(services.InvalidChatInput):
                services.conversation_context(self.owner, self.conversation.pk, limit=limit)

    def test_list_and_message_pagination_are_bounded(self):
        """Verify list and message pagination are bounded."""
        for _ in range(50):
            services.create_conversation(self.owner)
        response = self.client.get('/api/chat/conversations/')
        self.assertEqual(response.json()['count'], 51)
        self.assertEqual(len(response.json()['results']), 50)
        self.assertIsNotNone(response.json()['next'])
        self.assertEqual(len(self.client.get('/api/chat/conversations/?page=2').json()['results']), 1)
        for index in range(51):
            self.add_student(f'Question {index}')
        response = self.client.get(self.detail() + 'messages/')
        self.assertEqual(len(response.json()['results']), 50)
        self.assertEqual(response.json()['count'], 51)
        second = self.client.get(self.detail() + 'messages/?page=2').json()
        self.assertEqual([m['sequence'] for m in second['results']], [50])

    def test_chat_models_are_never_registered_for_administrator_browsing(self):
        """Verify chat models are never registered for administrator browsing."""
        for model in (Conversation, Message, Citation):
            self.assertNotIn(model, admin.site._registry)

    def test_storage_errors_return_generic_response_without_private_debug_data(self):
        """Verify storage errors return generic response without private debug data."""
        for error in (OperationalError('Database private connection details'), RuntimeError('Private question debug context')):
            with patch('chat.services.append_student_message', side_effect=error), self.assertLogs('chat.views', level='WARNING') as logs:
                response = self.mutate(self.detail() + 'messages/', {'content': 'Private question input'})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn(str(error), response.content.decode() + str(logs.output))
            self.assertNotIn('Private question input', response.content.decode() + str(logs.output))
        self.assertFalse(self.conversation.messages.exists())
