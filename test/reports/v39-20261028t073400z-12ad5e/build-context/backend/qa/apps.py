"""Django application registration for qa.

The config registers this app; business workflows remain in explicit services.
"""

from django.apps import AppConfig


class QaConfig(AppConfig):
    """Register the qa app with Django without starting business processing."""
    name = 'qa'
