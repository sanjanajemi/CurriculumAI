"""Regression tests for the knowledge backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from datetime import timedelta
import json
from unittest.mock import patch
import uuid

from django.contrib.auth import get_user_model
from django.db import connection, DatabaseError
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from chat.models import Citation, Conversation, Message
from .deletion import process_due_deletions, request_deletion, undo_deletion
from .models import DocumentChunk, KnowledgeSource
from .serializers import KnowledgeSourceUsageSerializer
from .usage import sources_with_usage


class SourceUsageTests(TestCase):
    """Regression scenarios for Source Usage Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated SourceUsageTests fixtures for repeatable regression checks."""
        self.admin = get_user_model().objects.create_user(email='usage-admin@example.com', is_staff=True)
        self.student = get_user_model().objects.create_user(email='usage-private-student@example.com')
        self.other = get_user_model().objects.create_user(email='usage-other-student@example.com')
        self.source = self.new_source()
        self.client = APIClient()
        self.client.force_login(self.admin)

    def new_source(self, **fields):
        """Create an independent source fixture for aggregate usage checks."""
        values = dict(title='Usage fixture', source_type='WEBSITE', source_url='https://example.com/scala', status='INDEXED')
        values.update(fields)
        return KnowledgeSource.objects.create(**values)

    def conversation(self, owner=None):
        # Deliberately opaque/non-decryptable fixtures prove aggregates do not
        # depend on content availability or an encryption/decryption operation.
        """Create an isolated owner-linked conversation fixture for counting tests."""
        return Conversation.objects.create(owner=owner or self.student, title_ciphertext=b'opaque-title-bytes')

    def message(self, conversation, tier='TIER_1', role='ASSISTANT'):
        """Create a fixture turn with controlled role/tier metadata."""
        return Message.objects.create(conversation=conversation, sequence=conversation.messages.count(),
            role=role, tier=tier if role == 'ASSISTANT' else '', content_ciphertext=b'opaque-message-bytes',
            fallback_reason='EMPTY_CORPUS' if role == 'ASSISTANT' and tier == 'TIER_2' else '')

    def cite(self, message, source=None, *, null_source=False, snapshot=None, chunk=None):
        """Attach controlled source citations to a fixture message, including duplicate-use
        scenarios.
        """
        source = source or self.source
        return Citation.objects.create(message=message, source=None if null_source else source, chunk=chunk,
            position=message.citations.count() + 1, source_identifier_snapshot=snapshot or source.pk,
            source_title_snapshot='Preserved title', source_type_snapshot='WEBSITE',
            source_url_snapshot='https://example.com/scala', locator_snapshot='Pattern matching section')

    def counts(self, source=None):
        """Evaluate the source's two distinct usage annotations for assertions."""
        row = sources_with_usage().get(pk=(source or self.source).pk)
        return row.distinct_user_count, row.conversation_count

    def detail_url(self, source=None):
        """Return the fixture source's existing detail route for permission/response
        checks.
        """
        return f'/api/knowledge/sources/{(source or self.source).pk}/'

    def test_unused_source_returns_integer_zeros(self):
        """Verify unused source returns integer zeros."""
        data = self.client.get(self.detail_url()).data
        self.assertEqual((data['distinct_user_count'], data['conversation_count']), (0, 0))
        self.assertIs(type(data['distinct_user_count']), int)
        self.assertIs(type(data['conversation_count']), int)

    def test_one_user_one_source_once(self):
        """Verify one user one source once."""
        self.cite(self.message(self.conversation()))
        self.assertEqual(self.counts(), (1, 1))

    def test_same_user_repeated_answers_same_conversation_count_once(self):
        """Verify same user repeated answers same conversation count once."""
        conversation = self.conversation()
        for _ in range(5):
            self.cite(self.message(conversation))
        self.assertEqual(self.counts(), (1, 1))

    def test_same_user_multiple_conversations(self):
        """Verify same user multiple conversations."""
        for _ in range(3):
            self.cite(self.message(self.conversation()))
        self.assertEqual(self.counts(), (1, 3))

    def test_multiple_users_and_conversations_count_independently(self):
        """Verify multiple users and conversations count independently."""
        for owner in (self.student, self.student, self.other):
            self.cite(self.message(self.conversation(owner)))
        self.assertEqual(self.counts(), (2, 3))

    def test_duplicate_source_citations_do_not_inflate_either_count(self):
        """Verify duplicate source citations do not inflate either count."""
        message = self.message(self.conversation())
        for _ in range(8):
            self.cite(message)
        self.assertEqual(self.counts(), (1, 1))
        self.cite(self.message(message.conversation))
        self.assertEqual(self.counts(), (1, 1))

    def test_multiple_sources_have_independent_counts(self):
        """Verify multiple sources have independent counts."""
        other_source = self.new_source()
        first = self.message(self.conversation())
        self.cite(first)
        self.cite(first, other_source)
        self.cite(self.message(self.conversation(self.other)), other_source)
        self.assertEqual(self.counts(), (1, 1))
        self.assertEqual(self.counts(other_source), (2, 2))

    def test_tier2_citations_are_excluded(self):
        """Verify tier2 citations are excluded."""
        self.cite(self.message(self.conversation(), tier='TIER_2'))
        self.assertEqual(self.counts(), (0, 0))

    def test_student_messages_with_citations_are_excluded(self):
        """Verify student messages with citations are excluded."""
        self.cite(self.message(self.conversation(), role='STUDENT'))
        self.assertEqual(self.counts(), (0, 0))

    def test_mixed_tiers_count_only_grounded_assistant_usage(self):
        """Verify mixed tiers count only grounded assistant usage."""
        conversation = self.conversation()
        for tier, role in (('TIER_2', 'ASSISTANT'), ('', 'STUDENT'), ('TIER_1', 'ASSISTANT')):
            self.cite(self.message(conversation, tier=tier, role=role))
        self.cite(self.message(self.conversation(self.other), tier='TIER_2'))
        self.assertEqual(self.counts(), (1, 1))

    def test_inactive_registered_students_still_count(self):
        """Verify inactive registered students still count."""
        self.student.is_active = False
        self.student.save(update_fields=['is_active'])
        self.cite(self.message(self.conversation()))
        self.assertEqual(self.counts(), (1, 1))

    def test_staff_and_superuser_fixture_conversations_are_not_student_usage(self):
        """Verify staff and superuser fixture conversations are not student usage."""
        superuser = get_user_model().objects.create_user(email='usage-super@example.com', is_superuser=True)
        for owner in (self.admin, superuser):
            self.cite(self.message(self.conversation(owner)))
        self.assertEqual(self.counts(), (0, 0))

    def test_live_foreign_key_not_snapshot_identifier_controls_counts(self):
        """Verify live foreign key not snapshot identifier controls counts."""
        other_source = self.new_source()
        self.cite(self.message(self.conversation()), snapshot=other_source.pk)
        self.assertEqual(self.counts(), (1, 1))
        self.assertEqual(self.counts(other_source), (0, 0))

    def test_null_source_with_matching_snapshot_does_not_count(self):
        """Verify null source with matching snapshot does not count."""
        self.cite(self.message(self.conversation()), null_source=True, snapshot=self.source.pk)
        self.assertEqual(self.counts(), (0, 0))

    def test_chunk_set_null_does_not_lose_source_usage(self):
        """Verify chunk set null does not lose source usage."""
        material = DocumentChunk.objects.create(source=self.source, chunk_index=0, text='Course excerpt')
        citation = self.cite(self.message(self.conversation()), chunk=material)
        material.delete()
        citation.refresh_from_db()
        self.assertIsNone(citation.chunk_id)
        self.assertEqual(self.counts(), (1, 1))

    def test_existing_source_status_does_not_erase_historical_usage(self):
        """Verify existing source status does not erase historical usage."""
        self.cite(self.message(self.conversation()))
        for status in KnowledgeSource.Status.values:
            with self.subTest(status=status):
                KnowledgeSource.objects.filter(pk=self.source.pk).update(status=status)
                self.assertEqual(self.counts(), (1, 1))

    def test_pending_deletion_and_undo_preserve_usage(self):
        """Verify pending deletion and undo preserve usage."""
        self.cite(self.message(self.conversation()))
        request_deletion(self.admin, self.source.pk)
        self.assertEqual(self.counts(), (1, 1))
        undo_deletion(self.admin, self.source.pk)
        self.assertEqual(self.counts(), (1, 1))

    def test_hard_deleted_source_is_not_recreated_and_snapshots_remain(self):
        """Verify hard deleted source is not recreated and snapshots remain."""
        material = DocumentChunk.objects.create(source=self.source, chunk_index=0, text='Course excerpt')
        citation = self.cite(self.message(self.conversation()), chunk=material)
        snapshot = {field.name: getattr(citation, field.name) for field in Citation._meta.fields
                    if field.name.endswith('_snapshot')}
        source_id = self.source.pk
        requested = request_deletion(self.admin, source_id)
        with patch('knowledge.deletion.timezone.now', return_value=requested.delete_after):
            self.assertEqual(process_due_deletions().deleted, 1)
        self.assertEqual(list(sources_with_usage()), [])
        self.assertEqual(self.client.get(f'/api/knowledge/sources/{source_id}/').status_code, 404)
        citation.refresh_from_db()
        self.assertIsNone(citation.source_id)
        self.assertIsNone(citation.chunk_id)
        for name, value in snapshot.items():
            self.assertEqual(getattr(citation, name), value)
        self.assertTrue(Message.objects.filter(pk=citation.message_id).exists())
        self.assertTrue(Conversation.objects.filter(pk=citation.message.conversation_id).exists())
        self.assertFalse(KnowledgeSource.objects.filter(pk=source_id).exists())

    def test_conversation_and_account_deletion_update_live_counts(self):
        """Verify conversation and account deletion update live counts."""
        first, second = self.conversation(), self.conversation(self.other)
        self.cite(self.message(first))
        self.cite(self.message(second))
        self.assertEqual(self.counts(), (2, 2))
        first.delete()
        self.assertEqual(self.counts(), (1, 1))
        self.other.delete()
        self.assertEqual(self.counts(), (0, 0))

    def test_admin_list_and_detail_expose_same_aggregate_fields(self):
        """Verify admin list and detail expose same aggregate fields."""
        self.cite(self.message(self.conversation()))
        detail = self.client.get(self.detail_url())
        listing = self.client.get('/api/knowledge/sources/')
        self.assertEqual((detail.status_code, listing.status_code), (200, 200))
        self.assertEqual(detail.data['distinct_user_count'], 1)
        self.assertEqual(detail.data['conversation_count'], 1)
        self.assertEqual(listing.data['results'][0], detail.data)
        self.assertIn('no-store', detail['Cache-Control'])

    def test_student_guest_and_inactive_administrator_denied(self):
        """Verify student guest and inactive administrator denied."""
        for owner in (None, self.student):
            self.client.logout()
            if owner:
                self.client.force_login(owner)
            for url in ('/api/knowledge/sources/', self.detail_url()):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.admin.is_active = False
        self.admin.save(update_fields=['is_active'])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 403)

    def test_responses_have_no_private_content_identity_or_conversation_ids(self):
        """Verify responses have no private content identity or conversation ids."""
        self.student.last_activity_at = timezone.now() - timedelta(days=500)
        self.student.save(update_fields=['last_activity_at'])
        conversation = self.conversation()
        self.cite(self.message(conversation))
        data = self.client.get(self.detail_url()).data
        body = json.dumps(data)
        for value in (self.student.email, self.other.email, str(conversation.pk),
                      'opaque-title-bytes', 'opaque-message-bytes'):
            self.assertNotIn(value, body)
        for field in ('last_activity_at', 'owner', 'owner_id', 'user_id', 'users', 'conversation_id',
                      'conversation_ids', 'messages', 'content', 'content_ciphertext', 'title_ciphertext', 'citations'):
            self.assertNotIn(field, data)
        self.assertEqual(set(data), {
            'id', 'title', 'source_type', 'original_filename', 'source_url', 'status', 'current_stage',
            'failed_stage', 'error_message', 'uploaded_at', 'processing_started_at', 'processing_completed_at',
            'deletion_requested_at', 'delete_after', 'undo_available', 'distinct_user_count', 'conversation_count',
        })

    def test_aggregation_does_not_select_sensitive_chat_or_user_columns(self):
        """Verify aggregation does not select sensitive chat or user columns."""
        self.cite(self.message(self.conversation()))
        with CaptureQueriesContext(connection) as captured:
            data = KnowledgeSourceUsageSerializer(list(sources_with_usage()), many=True).data
        self.assertEqual(len(captured), 1)
        sql = captured[0]['sql']
        self.assertIn('COUNT(DISTINCT', sql)
        for column in ('"content_ciphertext"', '"title_ciphertext"', '"last_activity_at"', '"email"'):
            self.assertNotIn(column, sql)
        self.assertEqual(data[0]['distinct_user_count'], 1)

    def test_no_decryption_or_openai_call_for_statistics(self):
        """Verify no decryption or openai call for statistics."""
        self.cite(self.message(self.conversation()))
        with patch('chat.encryption.decrypt_text', side_effect=AssertionError('Do not decrypt')) as decrypt, \
                patch('qa.generation.openai_provider.OpenAI', side_effect=AssertionError('Do not generate')) as generation, \
                patch('knowledge.embeddings.openai_provider.OpenAI', side_effect=AssertionError('Do not embed')) as embedding:
            self.assertEqual(self.client.get(self.detail_url()).status_code, 200)
            self.assertEqual(self.client.get('/api/knowledge/sources/').status_code, 200)
        decrypt.assert_not_called()
        generation.assert_not_called()
        embedding.assert_not_called()

    def test_bulk_serialization_has_one_query_not_n_plus_one(self):
        """Verify bulk serialization has one query not n plus one."""
        for index in range(25):
            source = self.new_source(title=f'Source {index}')
            self.cite(self.message(self.conversation()), source)
        with self.assertNumQueries(1):
            data = KnowledgeSourceUsageSerializer(list(sources_with_usage()), many=True).data
        self.assertEqual(len(data), 26)
        self.assertEqual(sum(row['conversation_count'] for row in data), 25)

    def test_list_query_count_does_not_grow_per_source(self):
        """Verify list query count does not grow per source."""
        with CaptureQueriesContext(connection) as first:
            self.assertEqual(self.client.get('/api/knowledge/sources/').status_code, 200)
        for index in range(15):
            self.cite(self.message(self.conversation()), self.new_source(title=f'Many source {index}'))
        with CaptureQueriesContext(connection) as many:
            response = self.client.get('/api/knowledge/sources/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(many), len(first))
        self.assertEqual(len(response.data['results']), 16)

    def test_pagination_and_custom_queryset_preserve_source_order(self):
        """Verify pagination and custom queryset preserve source order."""
        for index in range(51):
            self.new_source(title=f'Pagination {index}')
        first = self.client.get('/api/knowledge/sources/').data
        second = self.client.get('/api/knowledge/sources/?page=2').data
        self.assertEqual(first['count'], 52)
        self.assertEqual(len(first['results']), 50)
        self.assertEqual(len(second['results']), 2)
        self.assertEqual(first['results'][0]['id'], str(self.source.pk))
        selected = sources_with_usage(KnowledgeSource.objects.filter(pk=self.source.pk))
        self.assertEqual([row.pk for row in selected], [self.source.pk])

    def test_client_cannot_supply_counts_or_request_user_breakdown(self):
        """Verify client cannot supply counts or request user breakdown."""
        self.cite(self.message(self.conversation()))
        response = self.client.get(f'/api/knowledge/sources/?user_id={self.other.pk}&conversation_id={uuid.uuid4()}')
        self.assertEqual(response.data['results'][0]['distinct_user_count'], 1)
        response = self.client.post('/api/knowledge/sources/website/', {
            'source_url': 'https://example.com/new', 'distinct_user_count': 999,
        }, format='json')
        self.assertEqual(response.status_code, 400)

    def test_missing_source_and_database_error_safe(self):
        """Verify missing source and database error safe."""
        self.assertEqual(self.client.get(f'/api/knowledge/sources/{uuid.uuid4()}/').status_code, 404)
        with patch('knowledge.views.sources_with_usage', side_effect=DatabaseError('private database secret')):
            response = self.client.get(self.detail_url())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private database secret', response.content.decode())
