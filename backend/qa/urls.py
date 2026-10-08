"""QA HTTP routing; orchestration and encrypted persistence remain in services."""
from django.urls import path

from .views import AnswerView

app_name = 'qa'
urlpatterns = [path('answer/', AnswerView.as_view(), name='answer')]
