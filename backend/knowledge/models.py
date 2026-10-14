"""Source lifecycle, source-owned text chunks and the fixed 1536-dimensional pgvector
schema contract.

Belongs to knowledge.
"""

import uuid

from django.conf import settings
from django.db import models
from pgvector.django import VectorField

from .embedding_config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL_ID


class KnowledgeSource(models.Model):
    """One administrator-registered file or website in the shared corpus.

    Status gates retrieval; stage/error/attempt metadata supports the persistent worker.
    Deletion timestamps and prior state support undo. Private file names are not API
    fields.
    """
    class SourceType(models.TextChoices):
        """Explicit source type vocabulary shared by validation, persistence and service
        decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        PPTX = "PPTX", "PowerPoint"
        PDF = "PDF", "PDF"
        DOCX = "DOCX", "Word document"
        WEBSITE = "WEBSITE", "Website"

    class Status(models.TextChoices):
        """Explicit status vocabulary shared by validation, persistence and service
        decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        QUEUED = "QUEUED", "Queued"
        PROCESSING = "PROCESSING", "Processing"
        INDEXED = "INDEXED", "Indexed"
        FAILED = "FAILED", "Failed"
        PENDING_DELETION = "PENDING_DELETION", "Pending deletion"

    class Stage(models.TextChoices):
        """Explicit stage vocabulary shared by validation, persistence and service
        decisions.

        Distinct values preserve the meaning of each lifecycle or response-origin
        outcome.
        """
        FILE_VALIDATION = "FILE_VALIDATION", "File / URL validation"
        FILE_STORAGE = "FILE_STORAGE", "File storage / source acquisition"
        TEXT_EXTRACTION = "TEXT_EXTRACTION", "Text extraction"
        CLEANING = "CLEANING", "Cleaning / normalisation"
        CHUNKING = "CHUNKING", "Chunking"
        METADATA_ATTACHMENT = "METADATA_ATTACHMENT", "Metadata attachment"
        EMBEDDING_GENERATION = "EMBEDDING_GENERATION", "Embedding generation"
        VECTOR_INDEXING = "VECTOR_INDEXING", "Vector storage verification"
        FINAL_VERIFICATION = "FINAL_VERIFICATION", "Final verification"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    source_type = models.CharField(max_length=16, choices=SourceType.choices)
    original_filename = models.CharField(max_length=255, blank=True)
    file = models.FileField(upload_to="knowledge_sources/%Y/%m/", blank=True)
    # NULL keeps redundant legacy rows intact; every new file is hashed by the service.
    content_hash = models.CharField(max_length=64, null=True, blank=True, editable=False)
    source_url = models.URLField(max_length=2048, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="uploaded_sources",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True
    )
    current_stage = models.CharField(max_length=20, choices=Stage.choices, blank=True)
    failed_stage = models.CharField(max_length=20, choices=Stage.choices, blank=True)
    ingestion_attempt_id = models.UUIDField(null=True, blank=True, editable=False)
    error_message = models.TextField(blank=True, help_text="Administrator-safe failure reason only.")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    processing_completed_at = models.DateTimeField(null=True, blank=True)
    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    delete_after = models.DateTimeField(null=True, blank=True)
    status_before_deletion = models.CharField(max_length=20, choices=Status.choices, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        ordering = ["uploaded_at", "id"]
        indexes = [models.Index(fields=["status", "uploaded_at"], name="source_queue_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=['content_hash'],
                condition=models.Q(source_type__in=['PDF', 'PPTX', 'DOCX'], content_hash__isnull=False),
                name='source_binary_hash_unique',
            ),
            models.CheckConstraint(
                condition=models.Q(content_hash__isnull=True) | models.Q(
                    source_type__in=['PDF', 'PPTX', 'DOCX'], content_hash__regex=r'^[0-9a-f]{64}$'),
                name='source_binary_hash_valid',
            ),
            models.UniqueConstraint(
                fields=['status'], condition=models.Q(status='PROCESSING'),
                name='single_processing_source',
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["QUEUED", "PROCESSING", "INDEXED", "FAILED", "PENDING_DELETION"]),
                name="source_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(source_type="WEBSITE", file="") & ~models.Q(source_url="")
                ) | (
                    models.Q(source_type__in=["PPTX", "PDF", "DOCX"], source_url="") & ~models.Q(file="")
                ),
                name="source_input_matches_type",
            ),
        ]

    def __str__(self):
        """Return the source display title; private storage paths are not included."""
        return self.title


class DocumentChunk(models.Model):
    """Source-owned retrieval text, location metadata and optional pgvector embedding.

    (source, chunk_index) is unique. Vectors use the fixed embedding model/dimension
    contract. Source deletion cascades here; citations keep independent snapshots.
    """
    source = models.ForeignKey(KnowledgeSource, on_delete=models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    text = models.TextField()
    page_number = models.PositiveIntegerField(null=True, blank=True)
    slide_number = models.PositiveIntegerField(null=True, blank=True)
    locator = models.CharField(max_length=512, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS, null=True, blank=True)
    embedding_model = models.CharField(max_length=128, blank=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        ordering = ["source_id", "chunk_index"]
        constraints = [
            models.UniqueConstraint(fields=["source", "chunk_index"], name="source_chunk_index_unique"),
            models.CheckConstraint(
                condition=(models.Q(embedding__isnull=True, embedding_model='')
                           | models.Q(embedding__isnull=False, embedding_model=EMBEDDING_MODEL_ID)),
                name='chunk_embedding_model_valid',
            ),
        ]
