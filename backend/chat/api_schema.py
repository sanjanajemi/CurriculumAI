"""Document owner-only encrypted conversation storage without decrypting any records."""
from config.schema import PAGE, operation, page_serializer
from drf_spectacular.utils import OpenApiParameter
from .serializers import (
    ConversationSerializer, CreateConversationSerializer, DeleteConversationSerializer,
    MessageSerializer, RenameConversationSerializer, StudentMessageSerializer,
)

CHAT_SCHEMAS = {
    'ConversationListView': {
        'get': operation('Conversations', 'List the student’s own conversations', 'student',
            operation_id='chat_conversations_list',
            response=page_serializer('ConversationPage', ConversationSerializer),
            parameters=(PAGE, OpenApiParameter('archived', type=bool, description='False/default: active chats only. True: archived chats only.')),
            errors=(400, 403, 404, 503)),
        'post': operation('Conversations', 'Create an empty conversation', 'student',
            request=CreateConversationSerializer, response=ConversationSerializer, status=201, write=True,
            errors=(400, 403, 415, 503), description='The server assigns the owner. Titles and messages are encrypted in PostgreSQL; authorized read responses contain readable text over the protected transport.'),
    },
    'ConversationDetailView': {
        'get': operation('Conversations', 'Read an owned conversation', 'student', response=ConversationSerializer, errors=(403, 404, 503)),
        'patch': operation('Conversations', 'Rename an owned conversation', 'student', request=RenameConversationSerializer,
            response=ConversationSerializer, write=True, errors=(400, 403, 404, 415, 503)),
        'delete': operation('Conversations', 'Delete an owned conversation and its history', 'student',
            request=DeleteConversationSerializer, response=None, status=204, write=True, errors=(400, 403, 404, 415, 503),
            description='Requires confirm=true. Foreign conversation IDs return the same not-found response as absent IDs.'),
    },
    'ConversationArchiveView': {
        'post': operation('Conversations', 'Archive an owned conversation', 'student',
            request=CreateConversationSerializer, response=ConversationSerializer, write=True,
            errors=(400, 403, 404, 415, 503), description='Idempotent and non-destructive. Retains all messages, encryption and citations.'),
    },
    'ConversationRestoreView': {
        'post': operation('Conversations', 'Restore an owned archived conversation', 'student',
            request=CreateConversationSerializer, response=ConversationSerializer, write=True,
            errors=(400, 403, 404, 415, 503), description='Idempotently returns the chat to active history without regenerating content.'),
    },
    'ConversationMessagesView': {
        'get': operation('Conversations', 'Read owner-authorized message history', 'student',
            response=page_serializer('MessagePage', MessageSerializer), parameters=(PAGE,), errors=(403, 404, 503),
            description='Decrypts only the authorized page. Historical citation snapshots survive source deletion; source_available and source_availability_message indicate a deleted source.'),
        'post': operation('Conversations', 'Store a student message without generating an answer', 'student',
            request=StudentMessageSerializer, response=MessageSerializer, status=201, write=True, errors=(400, 403, 404, 415, 503),
            description='Storage only. Use POST /api/qa/answer/ for RAG. QA can reuse the matching latest unanswered student message rather than creating a duplicate.'),
    },
}
