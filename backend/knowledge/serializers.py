"""Safe source read fields, strict upload/URL inputs and annotated aggregate-only usage
fields.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from rest_framework import serializers
from django.utils import timezone

from .deletion import UNDO_WINDOW
from .models import KnowledgeSource
from .validation import InvalidSourceInput, validate_title, validate_upload, validate_website_url


class SourceInputSerializer(serializers.Serializer):
    """Strict administrator input boundary for titles and individual source submissions."""
    title = serializers.CharField(max_length=255, required=False, trim_whitespace=False)

    def to_internal_value(self, data):
        """Reject extra fields, repeated multipart values and explicit blank titles before
        registering a source.
        """
        if hasattr(data, 'keys') and set(data) - set(self.fields):
            raise serializers.ValidationError({'non_field_errors': ['Unexpected fields in request.']})
        if hasattr(data, 'getlist') and any(len(data.getlist(key)) != 1 for key in data):
            raise serializers.ValidationError({'non_field_errors': ['Send one value per field and one file per request.']})
        # DRF treats optional blank HTML-form fields as omitted; explicit blank is invalid.
        if hasattr(data, 'keys') and 'title' in data and (not isinstance(data['title'], str) or not data['title'].strip()):
            raise serializers.ValidationError({'title': ['Title must not be empty.']})
        return super().to_internal_value(data)

    def validate_title(self, value):
        """Translate safe domain title-validation errors into the serializer's title field."""
        try:
            return validate_title(value)
        except InvalidSourceInput as exc:
            raise serializers.ValidationError(exc.errors['title']) from None


class FileSourceSerializer(SourceInputSerializer):
    """Explicit API field contract for File Source.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    file = serializers.FileField(write_only=True)

    def validate_file(self, value):
        """Validate supported extension, actual format signature/package entries and
        declared size without extracting content.
        """
        try:
            validate_upload(value)
        except InvalidSourceInput as exc:
            raise serializers.ValidationError(exc.errors['file']) from None
        return value


class WebsiteSourceSerializer(SourceInputSerializer):
    """Explicit API field contract for Website Source.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    source_url = serializers.CharField(max_length=2048, trim_whitespace=False)

    def validate_source_url(self, value):
        """Validate registration-time public URL structure without DNS resolution or
        fetching.
        """
        try:
            return validate_website_url(value)
        except InvalidSourceInput as exc:
            raise serializers.ValidationError(exc.errors['source_url']) from None


class KnowledgeSourceSerializer(serializers.ModelSerializer):
    """Safe source metadata response excluding file storage names and paths."""
    undo_available = serializers.SerializerMethodField()

    def get_undo_available(self, source) -> bool:
        """Derive the undo flag from valid pending state and backend time strictly before
        the fixed deadline.
        """
        return bool(source.status == KnowledgeSource.Status.PENDING_DELETION
                    and source.deletion_requested_at is not None and source.delete_after is not None
                    and source.delete_after == source.deletion_requested_at + UNDO_WINDOW
                    and source.status_before_deletion in ('QUEUED', 'PROCESSING', 'INDEXED', 'FAILED')
                    and timezone.now() < source.delete_after)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = KnowledgeSource
        fields = ('id', 'title', 'source_type', 'original_filename', 'source_url', 'status',
                  'current_stage', 'failed_stage', 'error_message', 'uploaded_at',
                  'processing_started_at', 'processing_completed_at',
                  'deletion_requested_at', 'delete_after', 'undo_available')
        read_only_fields = fields


class KnowledgeSourceUsageSerializer(KnowledgeSourceSerializer):
    """List/detail response extending safe source fields with aggregate annotations.

    Requires sources_with_usage; serialization performs no per-source statistics query.
    """
    distinct_user_count = serializers.IntegerField(read_only=True)
    conversation_count = serializers.IntegerField(read_only=True)

    class Meta(KnowledgeSourceSerializer.Meta):
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        fields = KnowledgeSourceSerializer.Meta.fields + ('distinct_user_count', 'conversation_count')
        read_only_fields = fields
