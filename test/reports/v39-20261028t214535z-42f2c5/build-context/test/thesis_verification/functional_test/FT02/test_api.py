"""Thesis case FT02: actual assertions moved from test.backend.qa.test_api."""
from test.thesis_verification.shared.qa.test_api import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_api import AnswerAPITests as _AnswerAPITestsFixture


class AnswerAPITests(_AnswerAPITestsFixture):
    def test_guest_tier1_returns_only_safe_citation_snapshots(self):
        """Guest course answers have valid citations and no permanent conversation data."""
        evidence = self.evidence()
        response = self.ask()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual((data['tier'], data['fallback_reason'], data['notice']), ('TIER_1', None, ''))
        self.assertIn('[S1]', data['answer'])
        citation = data['citations'][0]
        self.assertEqual(citation['source_identifier_snapshot'], str(evidence.source_id))
        self.assertEqual((citation['marker'], citation['page_number_snapshot']), ('[S1]', 3))
        self.assertNotIn('chunk_id', citation)
        self.assertNotIn('private/', response.content.decode())
        self.assertIsNone(data['student_message_id'])
        self.assertIsNone(data['assistant_message_id'])
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())
        self.assertIn('no-store', response['Cache-Control'])

    def test_guest_empty_corpus_tier2_notice_and_no_citations(self):
        """Empty corpus has its own external notice and never persists guest history."""
        response = self.ask({'question': 'Explain that more simply.', 'guest_history': [
            {'role': 'user', 'content': 'What is pattern matching?'},
            {'role': 'assistant', 'content': 'It selects a case.'},
        ]})
        data = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((data['tier'], data['fallback_reason']), ('TIER_2', 'EMPTY_CORPUS'))
        self.assertEqual(data['notice'], NOTICES[FallbackReason.EMPTY_CORPUS])
        self.assertEqual(data['citations'], [])
        context = json.loads(self.external.generate.call_args.args[0].input)['conversation_context']
        self.assertEqual(context[-1]['content'], 'It selects a case.')
        self.assertFalse(Message.objects.exists())
