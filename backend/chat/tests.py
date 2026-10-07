"""Regression tests for the chat backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from knowledge.models import DocumentChunk, KnowledgeSource
from .models import Citation, Conversation, Message


class CoreRelationshipTests(TestCase):
    """Regression scenarios for Core Relationship Tests.

    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated CoreRelationshipTests fixtures for repeatable regression
        checks.
        """
        self.user = get_user_model().objects.create_user("student@example.com")
        self.source = KnowledgeSource.objects.create(
            title="Pattern matching", source_type=KnowledgeSource.SourceType.PDF,
            file="knowledge_sources/example.pdf", original_filename="example.pdf",
        )
        self.conversation = Conversation.objects.create(
            owner=self.user, title_ciphertext=b"opaque-title-fixture"
        )
        self.message = Message.objects.create(
            conversation=self.conversation, sequence=0, role=Message.Role.ASSISTANT,
            content_ciphertext=b"opaque-content-fixture", tier=Message.Tier.TIER_1,
        )
        self.citation = Citation.objects.create(
            message=self.message, source=self.source, position=0,
            source_identifier_snapshot=self.source.pk,
            source_title_snapshot=self.source.title,
            source_type_snapshot=self.source.source_type, page_number_snapshot=3,
        )

    def test_source_deletion_preserves_history_and_citation_snapshot(self):
        """Verify source deletion preserves history and citation snapshot."""
        source_id = self.source.pk
        chunk = DocumentChunk.objects.create(source=self.source, chunk_index=0, text="Course evidence")
        self.citation.chunk = chunk
        self.citation.save(update_fields=["chunk"])
        self.source.delete()
        self.assertFalse(DocumentChunk.objects.filter(source_id=source_id).exists())
        self.citation.refresh_from_db()
        self.assertIsNone(self.citation.source_id)
        self.assertIsNone(self.citation.chunk_id)
        self.assertEqual(self.citation.source_identifier_snapshot, source_id)
        self.assertEqual(self.citation.source_title_snapshot, "Pattern matching")
        self.assertEqual(self.citation.page_number_snapshot, 3)
        self.assertTrue(Message.objects.filter(pk=self.message.pk).exists())
        self.assertTrue(Conversation.objects.filter(pk=self.conversation.pk).exists())

    def test_chunk_deletion_preserves_citation_source_and_snapshot(self):
        """Verify chunk deletion preserves citation source and snapshot."""
        chunk = DocumentChunk.objects.create(source=self.source, chunk_index=0, text="Course evidence")
        self.citation.chunk = chunk
        self.citation.save(update_fields=["chunk"])
        self.assertEqual(list(chunk.citations.all()), [self.citation])
        chunk.delete()
        self.citation.refresh_from_db()
        self.assertIsNone(self.citation.chunk_id)
        self.assertEqual(self.citation.source_id, self.source.pk)
        self.assertEqual(self.citation.source_title_snapshot, "Pattern matching")
        self.assertEqual(self.citation.page_number_snapshot, 3)
        self.assertTrue(Message.objects.filter(pk=self.message.pk).exists())

    def test_citation_chunk_is_optional(self):
        """Verify citation chunk is optional."""
        self.citation.refresh_from_db()
        self.assertIsNone(self.citation.chunk_id)
        field = Citation._meta.get_field("chunk")
        self.assertTrue(field.null)
        self.assertTrue(field.blank)

    def test_account_deletion_removes_owned_history_but_preserves_corpus(self):
        """Verify account deletion removes owned history but preserves corpus."""
        self.user.delete()
        self.assertFalse(Conversation.objects.filter(pk=self.conversation.pk).exists())
        self.assertFalse(Message.objects.filter(pk=self.message.pk).exists())
        self.assertFalse(Citation.objects.filter(pk=self.citation.pk).exists())
        self.assertTrue(KnowledgeSource.objects.filter(pk=self.source.pk).exists())

    def test_owner_is_required_and_ciphertext_columns_are_binary(self):
        """Verify owner is required and ciphertext columns are binary."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Conversation.objects.create(title_ciphertext=b"opaque-title")
        with connection.cursor() as cursor:
            cursor.execute("SELECT data_type FROM information_schema.columns WHERE table_name IN ('chat_conversation', 'chat_message') AND column_name IN ('title_ciphertext', 'content_ciphertext')")
            self.assertEqual(sorted(row[0] for row in cursor.fetchall()), ["bytea", "bytea"])

    def test_chunk_uniqueness_and_embedding_columns(self):
        """Verify chunk uniqueness and embedding columns."""
        DocumentChunk.objects.create(source=self.source, chunk_index=0, text="Course evidence")
        self.assertEqual(
            [field.name for field in DocumentChunk._meta.fields],
            ["id", "source", "chunk_index", "text", "page_number", "slide_number", "locator", "metadata", "created_at", "embedding", "embedding_model"],
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT column_name, udt_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'knowledge_documentchunk'")
            columns = cursor.fetchall()
        self.assertTrue(columns)
        self.assertIn(("embedding", "vector"), columns)
        self.assertIn(("embedding_model", "varchar"), columns)
        self.assertEqual(DocumentChunk._meta.get_field('embedding').dimensions, 1536)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DocumentChunk.objects.create(source=self.source, chunk_index=0, text="Duplicate")

    def test_source_input_and_status_constraints(self):
        """Verify source input and status constraints."""
        for values in (
            {"source_type": "PDF", "source_url": "https://example.com"},
            {"source_type": "WEBSITE"},
            {"source_type": "PDF", "file": "example.pdf", "status": "UNKNOWN"},
        ):
            with self.subTest(values=values):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    KnowledgeSource.objects.create(title="Invalid", **values)

    def test_message_order_and_tier_constraints(self):
        """Verify message order and tier constraints."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Message.objects.create(conversation=self.conversation, sequence=0, role=Message.Role.STUDENT, content_ciphertext=b"opaque")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Message.objects.create(conversation=self.conversation, sequence=1, role=Message.Role.STUDENT, tier=Message.Tier.TIER_1, content_ciphertext=b"opaque")
