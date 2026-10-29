"""Thesis case E06: actual assertions moved from test.backend.qa.test_generation."""
from test.thesis_verification.shared.qa.test_generation import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_generation import GroundedGenerationTests as _GroundedGenerationTestsFixture


class GroundedGenerationTests(_GroundedGenerationTestsFixture):
    def test_citation_insert_failure_rolls_back_assistant_and_conversation_timestamp(self):
        user, conversation, _ = self.student_context()
        conversation.refresh_from_db()
        before = conversation.updated_at
        with patch('qa.generation.service.Citation.objects.bulk_create', side_effect=IntegrityError('private details')):
            self.assert_error('STORAGE_FAILURE', user=user, conversation_id=conversation.pk)
        conversation.refresh_from_db()
        self.assertEqual(conversation.updated_at, before)
        self.assertEqual(Message.objects.count(), 1)
        self.assertFalse(Citation.objects.exists())

    def test_encryption_failure_after_provider_does_not_write_partial_answer(self):
        user, conversation, _ = self.student_context()
        with patch('chat.services.encrypt_text', side_effect=ChatEncryptionError()):
            self.assert_error('ENCRYPTION_FAILURE', user=user, conversation_id=conversation.pk)
        self.provider.generate.assert_called_once()
        self.assertEqual(Message.objects.count(), 1)
        self.assertFalse(Citation.objects.exists())
