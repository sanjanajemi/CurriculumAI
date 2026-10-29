"""HTTP route table for knowledge.

Paths dispatch to thin permission-checked views; business operations live in services.
"""

from django.urls import path

from .views import (DeleteSourceView, RetrySourceView, SourceDetailView, SourceListView,
                    UndoDeleteSourceView, UploadSourceView, WebsiteSourceView)

app_name = 'knowledge'

urlpatterns = [
    path('sources/', SourceListView.as_view(), name='source-list'),
    path('sources/upload/', UploadSourceView.as_view(), name='source-upload'),
    path('sources/website/', WebsiteSourceView.as_view(), name='source-website'),
    path('sources/<uuid:source_id>/', SourceDetailView.as_view(), name='source-detail'),
    path('sources/<uuid:source_id>/retry/', RetrySourceView.as_view(), name='source-retry'),
    path('sources/<uuid:source_id>/delete/', DeleteSourceView.as_view(), name='source-delete'),
    path('sources/<uuid:source_id>/undo-delete/', UndoDeleteSourceView.as_view(), name='source-undo-delete'),
]
