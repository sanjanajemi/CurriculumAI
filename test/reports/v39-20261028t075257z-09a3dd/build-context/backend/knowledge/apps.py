"""Django application registration for knowledge.

The config registers this app; business workflows remain in explicit services.
"""

from django.apps import AppConfig


class KnowledgeConfig(AppConfig):
    """Register the knowledge app with Django without starting business processing."""
    name = 'knowledge'
