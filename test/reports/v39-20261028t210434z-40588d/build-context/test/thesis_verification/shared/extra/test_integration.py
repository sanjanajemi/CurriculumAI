"""Additional evidence absent from the existing regression selection."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from knowledge.ingestion import IngestionWorker
from knowledge.models import KnowledgeSource
from test.thesis_verification.shared.knowledge.test_extraction import pdf_bytes
from django.core.files.uploadedfile import SimpleUploadedFile
from qa.retrieval import retrieve
from test.thesis_verification.shared.qa.test_retrieval import provider


class IngestionRetrievalTests(TransactionTestCase):
    pass


class RestartPersistenceTests(TransactionTestCase):
    pass


# Export fixture context, including private helpers, to both test suites.
__all__ = [name for name in globals() if not name.startswith('__')]
