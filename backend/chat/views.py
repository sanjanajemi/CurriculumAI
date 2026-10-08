"""Student-only conversation CRUD/history HTTP adapters; this is not a question-answer
generation endpoint.

Belongs to chat; see docs/VIVA_GUIDE.md for the end-to-end design.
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
    ConversationSerializer, CreateConversationSerializer, DeleteConversationSerializer,
    MessageSerializer, RenameConversationSerializer, StudentMessageSerializer,
)

logger = logging.getLogger(__name__)


class ChatUnavailable(APIException):
    """Controlled Chat Unavailable boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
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
    """HTTP adapter for Conversation List.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def get(self, request):
        """Paginate only this student's conversations and decrypt authorized titles for the
        response.
        """
        paginator = ChatPagination()
        page = paginator.paginate_queryset(conversations_for_user(request.user), request)
        return paginator.get_paginated_response(ConversationSerializer(page, many=True).data)

    def post(self, request):
        """Validate an empty creation payload and delegate encrypted conversation creation
        to the storage service.
        """
        serializer = CreateConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = services.create_conversation(request.user)
        return Response(ConversationSerializer(conversation).data, status=status.HTTP_201_CREATED)


@extend_schema_view(**CHAT_SCHEMAS['ConversationDetailView'])
class ConversationDetailView(ConversationView):
    """HTTP adapter for Conversation Detail.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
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
    """HTTP adapter for Conversation Messages.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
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
