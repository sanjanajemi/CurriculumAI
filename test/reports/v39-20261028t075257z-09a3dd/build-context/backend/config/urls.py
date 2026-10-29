"""Root routing for accounts, private chats, administrator sources and student/guest QA.

Belongs to config.
"""
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    # CurriculumAI administration uses React and permission-checked /api/ routes.
    # Leaving Django's separate portal exposed would bypass the API login throttle.
    # The installed admin app and terminal createsuperuser command remain available.
    path('api/auth/', include('accounts.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/knowledge/', include('knowledge.urls')),
    path('api/qa/', include('qa.urls')),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]
