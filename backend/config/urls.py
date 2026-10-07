"""Root URL routing: accounts, chats and administrator sources; no QA HTTP endpoint is
registered.

Belongs to config; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/knowledge/', include('knowledge.urls')),
]
