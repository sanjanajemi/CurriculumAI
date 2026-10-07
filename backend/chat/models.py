"""Encrypted conversation/message storage and independent historical citation snapshots.

Belongs to chat; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

import uuid

from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """Student-owned history container with an encrypted title.

    Owner deletion cascades through messages and citations. UUIDs identify records
    but never replace owner permission checks; title_is_manual protects explicit
    renames.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    # Opaque bytes supplied by the Phase 6 encryption service; no plaintext default.
    title_ciphertext = models.BinaryField(editable=False)
    # Preserve explicit renames, including a manual title of "New chat".
    title_is_manual = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        ordering = ["-updated_at", "id"]
        indexes = [models.Index(fields=["owner", "-updated_at"], name="conversation_owner_idx")]

    def __str__(self):
        """Return the conversation identifier without decrypting its private title."""
        return f"Conversation {self.pk}"


class Message(models.Model):
    """Ordered encrypted conversation turn with constrained response origin.

    Student turns have no tier/reason. Tier 1 assistant turns have no fallback reason;
    Tier 2 turns require a known reason. Sequence is unique within a conversation.
    """
    class Role(models.TextChoices):
        """Explicit role vocabulary shared by validation, persistence and service
        decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        STUDENT = "STUDENT", "Student"
        ASSISTANT = "ASSISTANT", "Assistant"

    class Tier(models.TextChoices):
        """Explicit tier vocabulary shared by validation, persistence and service
        decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        TIER_1 = "TIER_1", "Course-grounded"
        TIER_2 = "TIER_2", "External AI"

    class FallbackReason(models.TextChoices):
        """Explicit fallback reason vocabulary shared by validation, persistence and
        service decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE", "Insufficient evidence"
        RETRIEVAL_FAILURE = "RETRIEVAL_FAILURE", "Retrieval unavailable"
        EMPTY_CORPUS = "EMPTY_CORPUS", "No indexed course material"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sequence = models.PositiveIntegerField()
    role = models.CharField(max_length=16, choices=Role.choices)
    content_ciphertext = models.BinaryField(editable=False)
    tier = models.CharField(max_length=8, choices=Tier.choices, blank=True)
    fallback_reason = models.CharField(max_length=32, choices=FallbackReason.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        ordering = ["conversation_id", "sequence"]
        constraints = [
            models.UniqueConstraint(fields=["conversation", "sequence"], name="message_sequence_unique"),
            models.CheckConstraint(
                condition=models.Q(role="STUDENT", tier="", fallback_reason="")
                | models.Q(role="ASSISTANT", tier="TIER_1", fallback_reason="")
                | models.Q(role="ASSISTANT", tier="TIER_2", fallback_reason__in=["INSUFFICIENT_EVIDENCE", "RETRIEVAL_FAILURE", "EMPTY_CORPUS"]),
                name="message_response_metadata_valid",
            ),
        ]

    def __str__(self):
        """Return the message identifier/role without decrypting its private content."""
        return f"Message {self.pk} ({self.role})"


class Citation(models.Model):
    """Traceable Tier 1 reference with independent generation-time snapshots.

    Message deletion cascades here; source/chunk deletion uses SET_NULL so historical
    answers retain readable title/type/filename/URL/location snapshots.
    """
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="citations")
    source = models.ForeignKey("knowledge.KnowledgeSource", on_delete=models.SET_NULL, null=True, blank=True, related_name="citations")
    chunk = models.ForeignKey(
        "knowledge.DocumentChunk",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="citations",
    )
    # Snapshots are independent of the live source and survive its hard deletion.
    source_identifier_snapshot = models.UUIDField()
    source_title_snapshot = models.CharField(max_length=255)
    source_type_snapshot = models.CharField(max_length=16, choices=[("PPTX", "PowerPoint"), ("PDF", "PDF"), ("DOCX", "Word document"), ("WEBSITE", "Website")])
    source_url_snapshot = models.URLField(max_length=2048, blank=True)
    original_filename_snapshot = models.CharField(max_length=255, blank=True)
    page_number_snapshot = models.PositiveIntegerField(null=True, blank=True)
    slide_number_snapshot = models.PositiveIntegerField(null=True, blank=True)
    locator_snapshot = models.CharField(max_length=512, blank=True)
    position = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        ordering = ["message_id", "position"]
        constraints = [models.UniqueConstraint(fields=["message", "position"], name="citation_position_unique")]
