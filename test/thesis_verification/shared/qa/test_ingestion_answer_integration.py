"""Bridge file ingestion to the QA HTTP boundary without external providers.

Uses DRF's in-process client, real PostgreSQL/pgvector and temporary storage.
This is not a live browser/server or live-model evaluation. Run only through
Django's test runner against an isolated database, never through manage.py shell.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from chat.encryption import message_content
from chat.models import Citation, Conversation
from knowledge.ingestion import IngestionWorker
from knowledge.models import KnowledgeSource
from test.thesis_verification.shared.knowledge.test_extraction import pdf_bytes
from qa.multiturn import answer_question
from test.thesis_verification.shared.qa.test_generation import QUESTION, TEXT, generation_provider
from test.thesis_verification.shared.qa.test_multiturn import external_provider
from test.thesis_verification.shared.qa.test_retrieval import provider as embedding_provider


@override_settings(
    CHAT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    EMBEDDING_MODEL='text-embedding-3-small',
    RETRIEVAL_TOP_K='5',
    RETRIEVAL_MAX_DISTANCE=None,
    ROUTING_MIN_SIMILARITY='0.70',
    CACHES={'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'ingestion-answer-integration',
    }},
)
class IngestionAnswerIntegrationTests(TransactionTestCase):
    """Exercise the missing ingestion-to-answer contract across actual services."""

    def setUp(self):
        media = Path(settings.BASE_DIR) / 'media'
        media.mkdir(exist_ok=True)
        temporary = TemporaryDirectory(prefix='ingestion-answer-', dir=media)
        self.addCleanup(temporary.cleanup)
        storage = override_settings(MEDIA_ROOT=temporary.name)
        storage.enable()
        self.addCleanup(storage.disable)
        for target in ('knowledge.embeddings.openai_provider.OpenAI',
                       'qa.generation.openai_provider.OpenAI'):
            guard = patch(target, side_effect=AssertionError('No live OpenAI calls allowed'))
            guard.start()
            self.addCleanup(guard.stop)
        User = get_user_model()
        self.administrator = User.objects.create_superuser('bridge-admin@example.com')
        self.student = User.objects.create_user('bridge-student@example.com')
        self.embedding = embedding_provider()
        self.grounded = generation_provider()
        self.external = external_provider()



# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
