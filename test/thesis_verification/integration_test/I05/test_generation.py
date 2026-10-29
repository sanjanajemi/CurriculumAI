"""Thesis case I05: actual assertions moved from test.backend.qa.test_generation."""
from test.thesis_verification.shared.qa.test_generation import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_generation import GroundedGenerationTests as _GroundedGenerationTestsFixture


class GroundedGenerationTests(_GroundedGenerationTestsFixture):
    def test_snapshots_for_website_pptx_docx_and_multiple_citations(self):
        website = source(title='Course website')
        website.source_url = 'https://example.com/scala?token=private#part'
        website.save(update_fields=['source_url'])
        slides = source(source_type='PPTX', title='Course slides')
        word = source(source_type='DOCX', title='Course handout')
        chunk(website, text='Website course evidence.', locator='Section: Matching')
        chunk(slides, text='Slide course evidence.', slide_number=7, locator='Slide 7')
        chunk(word, text='Handout course evidence.', locator='Paragraph 3')
        self.decision = self.route()
        self.provider.generate.return_value = {'supported': True,
            'answer': 'Course evidence. ' + ' '.join(f'[S{i}]' for i in range(1, 5)),
            'citations': [{'marker': f'[S{i}]', 'quote': c.text} for i, c in enumerate(self.decision.evidence, 1)]}
        user, conversation, _ = self.student_context()
        result = self.generate(user=user, conversation_id=conversation.pk)
        records = {c.source_type_snapshot: c for c in Citation.objects.filter(message_id=result.assistant_message_id)}
        self.assertEqual(set(records), {'PDF', 'WEBSITE', 'PPTX', 'DOCX'})
        self.assertEqual(records['WEBSITE'].source_url_snapshot, 'https://example.com/scala')
        self.assertEqual(records['PPTX'].slide_number_snapshot, 7)
        self.assertEqual(records['DOCX'].original_filename_snapshot, 'material.docx')
        self.assertNotIn('private', repr(result))

    def test_source_deletion_preserves_snapshots_and_encrypted_answer(self):
        user, conversation, _ = self.student_context()
        result = self.generate(user=user, conversation_id=conversation.pk)
        self.source.delete()
        citation = Citation.objects.get(message_id=result.assistant_message_id)
        self.assertIsNone(citation.source_id)
        self.assertIsNone(citation.chunk_id)
        self.assertEqual(citation.source_title_snapshot, 'Scala course PDF')
        self.assertEqual(citation.page_number_snapshot, 4)
        self.assertEqual(message_content(citation.message), result.answer)
