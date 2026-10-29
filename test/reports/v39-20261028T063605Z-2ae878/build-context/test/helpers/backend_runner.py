"""Use Django's real database/migration lifecycle with fail-closed provider guards."""
import os
import socket
from contextlib import ExitStack
from unittest.mock import patch

from django.test.runner import DiscoverRunner


class EvidenceRunner(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        original_connect = socket.socket.connect
        original_create = socket.create_connection
        database_addresses = {address[4][0] for address in socket.getaddrinfo('db', 5432)}

        def allowed(address):
            if isinstance(address, tuple) and str(address[0]) not in {'127.0.0.1', '::1', 'db', *database_addresses}:
                raise AssertionError('External network access is disabled in the verification suite.')

        def connect(instance, address):
            allowed(address)
            return original_connect(instance, address)

        def create(address, *args, **options):
            allowed(address)
            return original_create(address, *args, **options)

        with ExitStack() as guards:
            for target in ('knowledge.embeddings.openai_provider.OpenAI',
                           'qa.generation.openai_provider.OpenAI',
                           'qa.fallback.openai_provider.OpenAI'):
                guards.enter_context(patch(target, side_effect=AssertionError('No live OpenAI calls permitted')))
            guards.enter_context(patch('socket.socket.connect', connect))
            guards.enter_context(patch('socket.create_connection', create))
            # Compose also has an internal-only network and supplies no real API key.
            os.makedirs(os.environ['VERIFY39_RESULTS'], exist_ok=True)
            return super().run_tests(test_labels, **kwargs)
