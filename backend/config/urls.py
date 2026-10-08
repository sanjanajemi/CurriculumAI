"""Root routing for accounts, private chats, administrator sources and student/guest QA.

Belongs to config; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/knowledge/', include('knowledge.urls')),
    path('api/qa/', include('qa.urls')),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]
