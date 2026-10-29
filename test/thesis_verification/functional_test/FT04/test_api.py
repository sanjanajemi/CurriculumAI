"""Thesis case FT04: actual assertions moved from test.backend.qa.test_api."""
from test.thesis_verification.shared.qa.test_api import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_api import AnswerAPITests as _AnswerAPITestsFixture


class AnswerAPITests(_AnswerAPITestsFixture):
    def test_authenticated_tier1_persists_encrypted_messages_and_citations(self):
        """Owner requests save exactly one encrypted turn pair and source-linked citation."""
        conversation = self.student_conversation()
        evidence = self.evidence()
        response = self.ask({'question': 'Explain pattern matching.', 'conversation_id': str(conversation.pk)})
        self.assertEqual(response.status_code, 200)
        messages = list(conversation.messages.select_related('conversation').order_by('sequence'))
        self.assertEqual(len(messages), 2)
        self.assertEqual(message_content(messages[0]), 'Explain pattern matching.')
        self.assertEqual(message_content(messages[1]), response.json()['answer'])
        self.assertNotIn(response.json()['answer'].encode(), bytes(messages[1].content_ciphertext))
        citation = messages[1].citations.get()
        self.assertEqual((citation.source_id, citation.chunk_id), (evidence.source_id, evidence.pk))
        self.assertEqual(response.json()['assistant_message_id'], messages[1].pk)
