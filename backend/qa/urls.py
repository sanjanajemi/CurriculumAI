"""QA HTTP routing; orchestration and encrypted persistence remain in services."""
from django.urls import path

from .views import AnswerView
from .model_configuration_api import ModelConfigurationView

app_name = 'qa'
urlpatterns = [
    path('answer/', AnswerView.as_view(), name='answer'),
    path('admin/model-configuration/', ModelConfigurationView.as_view(), name='model-configuration'),
]
