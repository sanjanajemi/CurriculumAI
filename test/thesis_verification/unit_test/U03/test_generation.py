"""Thesis case U03: actual assertions moved from test.backend.qa.test_generation."""
from test.thesis_verification.shared.qa.test_generation import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_generation import GenerationPromptTests as _GenerationPromptTestsFixture
from test.thesis_verification.shared.qa.test_generation import ConstructorCitationRegressionTests as _ConstructorCitationRegressionTestsFixture


class GenerationPromptTests(_GenerationPromptTestsFixture):
    def test_unknown_noncanonical_and_unclosed_markers_rejected(self):
        for marker in ('[S999]', '[S0]', '[s1]', '[S01]', '[S 1]', '[S1',
                       '[ S1]', '[S-1]', '[S+1]', '[X1]', '[S1abc]'):
            with self.subTest(marker=marker):
                self.error(payload(f'A claim. [S1] {marker}'))

    def test_unused_missing_or_duplicate_citation_entries_rejected(self):
        values = [payload(), payload(), payload()]
        values[0]['citations'] = []
        values[1]['citations'].append({'marker': '[S2]', 'quote': 'A second course excerpt.'})
        values[2]['citations'] *= 2
        for value in values:
            with self.subTest(entries=len(value['citations'])):
                self.error(value)


class ConstructorCitationRegressionTests(_ConstructorCitationRegressionTestsFixture):
    #Final — Chapter 5 §5.6: citation quotations must remain exact and contiguous
    def test_unique_marker_cannot_use_reconstructed_or_noncontiguous_quote(self):
        """Uniqueness does not permit paraphrased or joined source fragments."""
        for quote in (
            'The primary constructor is defined in the class body.',
            f'{self.primary}\n{self.delegation}',
        ):
            with self.subTest(quote=quote):
                value = {
                    'supported': True, 'answer': f'{self.primary} [S1]',
                    'citations': [{'marker': '[S1]', 'quote': quote}],
                }
                with self.assertRaises(GenerationError) as caught:
                    validate_response(value, self.evidence)
                self.assertEqual(caught.exception.code, 'INVALID_CITATION')
