"""Strict student write inputs and owner-authorized decrypted read outputs with citation
snapshots.

Belongs to chat.
"""

from rest_framework import serializers

from .encryption import conversation_title, message_content
from .models import Citation, Conversation, Message
from .services import MESSAGE_LIMIT, TITLE_LIMIT


class StrictInputSerializer(serializers.Serializer):
    """Reject unrecognized student write fields at the API boundary.

    Clients must not select ownership, ciphertext, answer tier or citation metadata.
    """
    def to_internal_value(self, data):
        """Reject unknown write fields so clients cannot inject ownership, ciphertext or
        assistant metadata.
        """
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({'non_field_errors': ['Unexpected fields in request.']})
        return super().to_internal_value(data)


class CreateConversationSerializer(StrictInputSerializer):
    """Require an empty payload; ownership and encrypted title are server-selected."""
    pass


class ConversationListQuerySerializer(serializers.Serializer):
    """Default to active history; explicitly select archived records when requested."""
    archived = serializers.BooleanField(default=False)


class RenameConversationSerializer(StrictInputSerializer):
    """Accept only a bounded, nonblank replacement title."""
    title = serializers.CharField(max_length=TITLE_LIMIT, trim_whitespace=False)

    def validate_title(self, value):
        """Require a nonblank title and trim only its outer whitespace."""
        if not value.strip():
            raise serializers.ValidationError('Title must not be empty.')
        return value.strip()


class StudentMessageSerializer(StrictInputSerializer):
    """Accept bounded student text while preserving programming whitespace."""
    content = serializers.CharField(max_length=MESSAGE_LIMIT, trim_whitespace=False)

    def validate_content(self, value):
        """Reject blank messages while preserving the submitted programming text and
        indentation.
        """
        if not value.strip():
            raise serializers.ValidationError('Message must not be empty.')
        return value


class DeleteConversationSerializer(StrictInputSerializer):
    """Require explicit confirmation for owned-history deletion."""
    confirm = serializers.BooleanField()

    def validate_confirm(self, value):
        """Require explicit confirmation before deleting the owner's conversation."""
        if value is not True:
            raise serializers.ValidationError('Explicit conversation-deletion confirmation is required.')
        return value


class ConversationSerializer(serializers.ModelSerializer):
    """Decrypt an already authorised title without exposing stored ciphertext."""
    title = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ('id', 'title', 'created_at', 'updated_at', 'archived_at')
        read_only_fields = fields

    def get_title(self, conversation) -> str:
        """Decrypt the title of an already owner-authorized conversation for its read
        response.
        """
        return conversation_title(conversation)


class CitationSerializer(serializers.ModelSerializer):
    """Expose historical snapshots and whether the live source link still exists."""
    source_available = serializers.SerializerMethodField()
    source_availability_message = serializers.SerializerMethodField()

    class Meta:
        model = Citation
        fields = ('id', 'position', 'source_identifier_snapshot', 'source_title_snapshot',
                  'source_type_snapshot', 'source_url_snapshot', 'original_filename_snapshot',
                  'page_number_snapshot', 'slide_number_snapshot', 'locator_snapshot', 'source_available',
                  'source_availability_message')
        read_only_fields = fields

    def get_source_available(self, citation) -> bool:
        """Report whether the live source link still exists; pending sources exist even
        though new retrieval excludes them.
        """
        return citation.source_id is not None

    def get_source_availability_message(self, citation) -> str:
        """Show a fixed unavailable-source notice after SET_NULL deletion while retaining
        all snapshot details.
        """
        return '' if citation.source_id is not None else 'Source no longer available'


class MessageSerializer(serializers.ModelSerializer):
    """Decrypt an authorised message and include its citation snapshots."""
    content = serializers.SerializerMethodField()
    citations = CitationSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ('id', 'sequence', 'role', 'content', 'tier', 'fallback_reason', 'created_at', 'citations')
        read_only_fields = fields

    def get_content(self, message) -> str:
        """Decrypt an already owner-authorized message for its read response."""
        return message_content(message)
