"""Install test instrumentation only after Django has loaded the actual models."""
from django.apps import AppConfig


class VerificationConfig(AppConfig):
    name = 'test.helpers'
    label = 'verification39'

    def ready(self):
        from .live_budget import install
        install()
