"""Django application registration for accounts.

The config registers this app; business workflows remain in explicit services.
"""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Register the accounts app with Django without starting business processing."""
    name = 'accounts'
