"""Legacy guarded-empty-database regression runner; refuses populated application data and
never flushes it.

Belongs to backend entry points; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import os
import unittest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import connection
from django.test.utils import setup_test_environment, teardown_test_environment

from accounts.tests import UserModelTests
from accounts.test_auth import AuthenticationTests
from accounts.test_errors import AccountErrorTests
from accounts.test_login_throttle import LoginThrottleTests
from config.test_environment import EnvironmentConfigurationTests, BrowserOriginTests
from accounts.models import PendingEmailVerification
from accounts.test_registration import RegistrationTests
from accounts.test_account_management import AccountManagementTests, PasswordRecoveryTests
from chat.models import Citation, Conversation, Message
from chat.tests import CoreRelationshipTests
from chat.test_permissions import OwnershipPermissionTests
from chat.test_storage import ChatEncryptionTests, ConversationStorageTests
from knowledge.models import DocumentChunk, KnowledgeSource
from knowledge.test_uploads import SourceUploadTests, SourceValidationTests
from knowledge.test_extraction import FileExtractionTests, WebsiteExtractionTests, ExtractionPersistenceTests
from knowledge.test_chunking import CleaningTests, ChunkingTests, ChunkStorageTests
from knowledge.test_embeddings import OpenAIEmbeddingProviderTests, EmbeddingBatchTests, EmbeddingStorageTests
from knowledge.test_ingestion import (IngestionPipelineTests, IngestionLockTests, IngestionRetryTests,
                                     IngestionCommandTests, IngestionCommitTests)
from knowledge.test_deletion import SourceDeletionTests, DeletionCommandTests, DeletionConcurrencyTests
from knowledge.test_usage import SourceUsageTests
from qa.test_retrieval import RetrievalConfigurationTests, RetrievalTests, RetrievalAdapterTests
from qa.test_routing import (RoutingConfigurationTests, EvidenceRoutingTests,
                             QuestionRoutingTests, RoutingIntegrationTests)
from qa.test_generation import GenerationPromptTests, Tier1ProviderTests, GroundedGenerationTests
from qa.test_fallback import FallbackPromptTests, Tier2ProviderTests, FallbackGenerationTests, RoutedAnswerTests
from qa.test_multiturn import ConversationContextTests, MultiTurnRAGTests
from qa.test_api import AnswerAPITests
from config.test_openapi import OpenAPITests


def main():
    """Refuse populated application tables, run the full rollback/owned-fixture suite and
    require empty state afterward without flushing data.
    """
    models = (get_user_model(), KnowledgeSource, DocumentChunk, Conversation, Message, Citation,
              PendingEmailVerification, Session)
    if not connection.features.supports_transactions or not connection.features.uses_savepoints:
        raise SystemExit("Model checks require transactions and savepoints.")
    if any(model.objects.exists() for model in models):
        raise SystemExit("Refusing to run: core, verification and session tables must be empty. Use a separate test database.")
    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromTestCase(case)
        for case in (UserModelTests, CoreRelationshipTests, AuthenticationTests, AccountErrorTests,
                     LoginThrottleTests, EnvironmentConfigurationTests, BrowserOriginTests,
                     OwnershipPermissionTests, RegistrationTests,
                     PasswordRecoveryTests, AccountManagementTests,
                     ChatEncryptionTests, ConversationStorageTests,
                     SourceValidationTests, SourceUploadTests,
                     FileExtractionTests, WebsiteExtractionTests, ExtractionPersistenceTests,
                     CleaningTests, ChunkingTests, ChunkStorageTests,
                     OpenAIEmbeddingProviderTests, EmbeddingBatchTests, EmbeddingStorageTests,
                     IngestionPipelineTests, IngestionLockTests, IngestionRetryTests,
                     IngestionCommandTests, IngestionCommitTests,
                     RetrievalConfigurationTests, RetrievalTests, RetrievalAdapterTests,
                     RoutingConfigurationTests, EvidenceRoutingTests,
                     QuestionRoutingTests, RoutingIntegrationTests,
                     GenerationPromptTests, Tier1ProviderTests, GroundedGenerationTests,
                     FallbackPromptTests, Tier2ProviderTests, FallbackGenerationTests, RoutedAnswerTests,
                     ConversationContextTests, MultiTurnRAGTests, AnswerAPITests,
                     SourceDeletionTests, DeletionCommandTests, DeletionConcurrencyTests,
                     SourceUsageTests, OpenAPITests)
    )
    setup_test_environment()
    try:
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        teardown_test_environment()
    if any(model.objects.exists() for model in models):
        raise SystemExit("Unexpected data remained after the model checks.")
    print("Verified: all core, verification and session tables are empty after rollback and owned-fixture cleanup.")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
