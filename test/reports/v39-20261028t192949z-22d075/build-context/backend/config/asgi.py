"""Django ASGI deployment entry point.

Loads config.settings and exposes the standard server application callable;
source ingestion and deletion run in independent management-command processes.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_asgi_application()
