"""Thesis case U04: actual assertions moved from test.backend.qa.test_hybrid_routing."""
from test.thesis_verification.shared.qa.test_hybrid_routing import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_hybrid_routing import HybridRoutingTests as _HybridRoutingTestsFixture


class HybridRoutingTests(_HybridRoutingTestsFixture):
    #Final — Chapter 5 §5.4: supported evidence is not rejected by the diagnostic similarity cutoff
    def test_low_similarity_supported_answer_reaches_both_validation_layers(self):
        """A valid answer citing score 0.322 succeeds after routing AND generation checks."""
        response, _, embed, grounded, external = self.ask('What does filtering do?', self.supported())
        self.assertEqual(response.result.tier, 'TIER_1')
        citation, = response.result.citations
        self.assertEqual(citation.chunk_id, self.rows[4].pk)
        self.assertEqual(citation.source_identifier_snapshot, self.material.pk)
        self.assertEqual(citation.source_title_snapshot, self.material.title)
        self.assertEqual(citation.slide_number_snapshot, 5)
        self.assertEqual(citation.original_filename_snapshot, 'material.pptx')
        self.assertEqual(citation.locator_snapshot, 'Slide 5')
        data = json.loads(grounded.generate.call_args.args[0].input)
        self.assertEqual(data['evidence'], [
            {'marker': f'[S{i + 1}]', 'text': row.text} for i, row in enumerate(self.rows)])
        embed.embed_batch.assert_called_once()
        grounded.generate.assert_called_once()
        external.generate.assert_not_called()
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Citation.objects.exists())

    #Final — Chapter 5 §5.4: high similarity does not bypass whole-question support assessment
    def test_high_similarity_still_requires_semantic_support(self):
        """Near-domain similarity cannot overrule a supported=false assessment."""
        DocumentChunk.objects.filter(pk=self.rows[0].pk).update(
            embedding=vector(.98, math.sqrt(1 - .98 ** 2)))
        response, _, embed, grounded, external = self.ask(
            'Explain lock-free concurrent mutation.',
            {'supported': False, 'answer': 'Not covered by these excerpts.', 'citations': []})
        self.assert_insufficient(response.result)
        embed.embed_batch.assert_called_once()
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()

    def test_partial_support_dispatches_external_without_course_citations(self):
        """A supported filtering definition cannot cover an absent fold implementation."""
        response, _, _, grounded, external = self.ask(
            'Explain filtering and implement a fold.',
            {'supported': False, 'answer': 'Only filtering is covered.', 'citations': []})
        self.assert_insufficient(response.result)
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()
        self.assertFalse(Citation.objects.exists())
