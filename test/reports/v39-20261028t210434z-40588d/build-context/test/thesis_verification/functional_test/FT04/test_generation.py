"""Thesis case FT04: actual assertions moved from test.backend.qa.test_generation."""
from test.thesis_verification.shared.qa.test_generation import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_generation import GroundedGenerationTests as _GroundedGenerationTestsFixture


class GroundedGenerationTests(_GroundedGenerationTestsFixture):
    def test_citation_position_is_original_marker_not_renumbered(self):
        second = chunk(self.source, index=1, text='Other supported text.')
        self.decision = self.route()
        self.provider.generate.return_value = payload('Second only. [S2]', marker='[S2]', quote=second.text)
        user, conversation, _ = self.student_context()
        result = self.generate(user=user, conversation_id=conversation.pk)
        self.assertEqual(result.citations[0].marker, '[S2]')
        citation = Citation.objects.get(message_id=result.assistant_message_id)
        self.assertEqual((citation.position, citation.chunk_id), (2, second.pk))
