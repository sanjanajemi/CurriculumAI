"""Strict student write inputs and owner-authorized decrypted read outputs with citation
snapshots.

Belongs to chat; see docs/VIVA_GUIDE.md for the end-to-end design.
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
    """Explicit API field contract for Create Conversation.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    pass


class RenameConversationSerializer(StrictInputSerializer):
    """Explicit API field contract for Rename Conversation.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    title = serializers.CharField(max_length=TITLE_LIMIT, trim_whitespace=False)

    def validate_title(self, value):
        """Require a nonblank title and trim only its outer whitespace."""
        if not value.strip():
            raise serializers.ValidationError('Title must not be empty.')
        return value.strip()


class StudentMessageSerializer(StrictInputSerializer):
    """Explicit API field contract for Student Message.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    content = serializers.CharField(max_length=MESSAGE_LIMIT, trim_whitespace=False)

    def validate_content(self, value):
        """Reject blank messages while preserving the submitted programming text and
        indentation.
        """
        if not value.strip():
            raise serializers.ValidationError('Message must not be empty.')
        return value


class DeleteConversationSerializer(StrictInputSerializer):
    """Explicit API field contract for Delete Conversation.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    confirm = serializers.BooleanField()

    def validate_confirm(self, value):
        """Require explicit confirmation before deleting the owner's conversation."""
        if value is not True:
            raise serializers.ValidationError('Explicit conversation-deletion confirmation is required.')
        return value


class ConversationSerializer(serializers.ModelSerializer):
    """Explicit API field contract for Conversation.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    title = serializers.SerializerMethodField()

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = Conversation
        fields = ('id', 'title', 'created_at', 'updated_at')
        read_only_fields = fields

    def get_title(self, conversation) -> str:
        """Decrypt the title of an already owner-authorized conversation for its read
        response.
        """
        return conversation_title(conversation)


class CitationSerializer(serializers.ModelSerializer):
    """Explicit API field contract for Citation.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    source_available = serializers.SerializerMethodField()
    source_availability_message = serializers.SerializerMethodField()

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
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
    """Explicit API field contract for Message.

    Declared fields limit accepted or returned data; service logic enforces the business
    operation.
    """
    content = serializers.SerializerMethodField()
    citations = CitationSerializer(many=True, read_only=True)

    class Meta:
        """Django schema/serialization options; constraints and field allowlists are part
        of the application contract.
        """
        model = Message
        fields = ('id', 'sequence', 'role', 'content', 'tier', 'fallback_reason', 'created_at', 'citations')
        read_only_fields = fields

    def get_content(self, message) -> str:
        """Decrypt an already owner-authorized message for its read response."""
        return message_content(message)
