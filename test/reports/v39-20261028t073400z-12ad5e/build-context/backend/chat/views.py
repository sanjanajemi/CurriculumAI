"""Student-only conversation CRUD/history HTTP adapters; this is not a question-answer
generation endpoint.

Belongs to chat.
"""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from .api_schema import CHAT_SCHEMAS
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .encryption import ChatEncryptionError
from .permissions import IsConversationOwner
from .selectors import conversations_for_user
from .serializers import (
    ConversationSerializer, ConversationListQuerySerializer, CreateConversationSerializer, DeleteConversationSerializer,
    MessageSerializer, RenameConversationSerializer, StudentMessageSerializer,
)

logger = logging.getLogger(__name__)


class ChatUnavailable(APIException):
    """Fixed 503 response for unavailable conversation storage or encryption."""
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Conversation history is temporarily unavailable. Please try again later.'
    default_code = 'chat_unavailable'


class ChatPagination(PageNumberPagination):
    """Bound list-response size using the shared fifty-record page limit."""
    page_size = 50


@method_decorator(never_cache, name='dispatch')
@method_decorator(sensitive_post_parameters('title', 'content'), name='dispatch')
class ConversationView(APIView):
    """Student-owner chat API base with safe failures and protected content responses."""
    permission_classes = [IsConversationOwner]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def handle_exception(self, exc):
        """Convert encryption, access, input and unexpected storage failures into fixed
        safe API responses without logging plaintext.
        """
        if isinstance(exc, ChatEncryptionError):
            logger.warning('Chat encryption operation failed.')
            exc = ChatUnavailable()
        elif isinstance(exc, services.ChatAccessDenied):
            exc = PermissionDenied()
        elif isinstance(exc, services.InvalidChatInput):
            exc = ValidationError('Invalid conversation input.')
        elif not isinstance(exc, (APIException, Http404, DjangoPermissionDenied)):
            # Includes storage errors. Never expose traces or JSON message bodies, even in DEBUG.
            logger.warning('Conversation storage operation failed.')
            exc = ChatUnavailable()
        return super().handle_exception(exc)

    def owned_conversation(self, request, conversation_id):
        """Fetch from the owner-scoped queryset and apply object permission before
        serialization/decryption.
        """
        conversation = get_object_or_404(conversations_for_user(request.user), pk=conversation_id)
        self.check_object_permissions(request, conversation)
        return conversation


@extend_schema_view(**CHAT_SCHEMAS['ConversationListView'])
class ConversationListView(ConversationView):
    """List active chats (or explicitly archived chats) owned by the student; create empty chats."""
    def get(self, request):
        """Paginate only this student's conversations and decrypt authorized titles for the
        response.
        """
        paginator = ChatPagination()
        query = ConversationListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        conversations = conversations_for_user(request.user).filter(archived_at__isnull=not query.validated_data['archived'])
        page = paginator.paginate_queryset(conversations, request)
        return paginator.get_paginated_response(ConversationSerializer(page, many=True).data)

    def post(self, request):
        """Validate an empty creation payload and delegate encrypted conversation creation
        to the storage service.
        """
        serializer = CreateConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = services.create_conversation(request.user)
        return Response(ConversationSerializer(conversation).data, status=status.HTTP_201_CREATED)


@extend_schema_view(**CHAT_SCHEMAS['ConversationArchiveView'])
class ConversationArchiveView(ConversationView):
    """Non-destructive, owner-only archival; require an empty write payload and CSRF."""
    archived = True

    def post(self, request, conversation_id):
        """Move one owned conversation between lists without touching its history."""
        self.owned_conversation(request, conversation_id)
        serializer = CreateConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = services.set_conversation_archived(request.user, conversation_id, archived=self.archived)
        return Response(ConversationSerializer(conversation).data)


@extend_schema_view(**CHAT_SCHEMAS['ConversationRestoreView'])
class ConversationRestoreView(ConversationArchiveView):
    """Return archived history to the active list, retaining its original content."""
    archived = False


@extend_schema_view(**CHAT_SCHEMAS['ConversationDetailView'])
class ConversationDetailView(ConversationView):
    """Read, rename or delete a conversation after checking ownership."""
    def get(self, request, conversation_id):
        """Return one owner-authorized conversation's safe details and decrypted title."""
        return Response(ConversationSerializer(self.owned_conversation(request, conversation_id)).data)

    def patch(self, request, conversation_id):
        """Authorize the conversation, validate its replacement title and delegate the
        encrypted rename.
        """
        self.owned_conversation(request, conversation_id)
        serializer = RenameConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = services.rename_conversation(request.user, conversation_id, serializer.validated_data['title'])
        return Response(ConversationSerializer(conversation).data)

    def delete(self, request, conversation_id):
        """Authorize the conversation and require confirmation before cascading its stored
        history.
        """
        self.owned_conversation(request, conversation_id)
        serializer = DeleteConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.delete_conversation(request.user, conversation_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(**CHAT_SCHEMAS['ConversationMessagesView'])
class ConversationMessagesView(ConversationView):
    """Read owned history or append a student turn without generating an answer."""
    def get(self, request, conversation_id):
        """Read ordered owner-authorized history with related citations prefetched to avoid
        per-message citation queries.
        """
        conversation = self.owned_conversation(request, conversation_id)
        messages = conversation.messages.select_related('conversation').prefetch_related('citations').order_by('sequence')
        paginator = ChatPagination()
        page = paginator.paginate_queryset(messages, request)
        return paginator.get_paginated_response(MessageSerializer(page, many=True).data)

    def post(self, request, conversation_id):
        """Store one encrypted student message; this storage endpoint does not generate an
        assistant answer.
        """
        self.owned_conversation(request, conversation_id)
        serializer = StudentMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = services.append_student_message(request.user, conversation_id, serializer.validated_data['content'])
        return Response(MessageSerializer(message).data, status=status.HTTP_201_CREATED)
