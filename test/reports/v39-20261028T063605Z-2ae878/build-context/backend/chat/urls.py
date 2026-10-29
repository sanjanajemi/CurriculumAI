"""HTTP route table for chat.

Paths dispatch to thin permission-checked views; business operations live in services.
"""

from django.urls import path

from .views import ConversationArchiveView, ConversationRestoreView, ConversationDetailView, ConversationListView, ConversationMessagesView

app_name = 'chat'

urlpatterns = [
    path('conversations/', ConversationListView.as_view(), name='conversation-list'),
    path('conversations/<uuid:conversation_id>/', ConversationDetailView.as_view(), name='conversation-detail'),
    path('conversations/<uuid:conversation_id>/messages/', ConversationMessagesView.as_view(), name='conversation-messages'),
    path('conversations/<uuid:conversation_id>/archive/', ConversationArchiveView.as_view(), name='conversation-archive'),
    path('conversations/<uuid:conversation_id>/restore/', ConversationRestoreView.as_view(), name='conversation-restore'),
]
