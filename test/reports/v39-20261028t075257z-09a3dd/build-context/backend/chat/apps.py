"""Django application registration for chat.

The config registers this app; business workflows remain in explicit services.
"""

from django.apps import AppConfig


class ChatConfig(AppConfig):
    """Register the chat app with Django without starting business processing."""
    name = 'chat'
