"""Thesis case E05: actual assertions moved from test.backend.qa.test_generation."""
from test.thesis_verification.shared.qa.test_generation import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_generation import GenerationPromptTests as _GenerationPromptTestsFixture
from test.thesis_verification.shared.qa.test_generation import ConstructorCitationRegressionTests as _ConstructorCitationRegressionTestsFixture


class GenerationPromptTests(_GenerationPromptTestsFixture):
    def test_no_inline_citation_rejected(self):
        self.error(payload('An uncited answer.'))

    def test_wrong_chunk_quote_unknown_marker_and_blank_quote_rejected(self):
        for marker, quote in (('[S1]', 'invented evidence'), ('[S1]', 'A second course excerpt.'),
                              ('[X1]', TEXT), ('[S1]', ''), ('[S1]', 7)):
            with self.subTest(marker=marker, quote=quote):
                self.error(payload(marker=marker, quote=quote))


class ConstructorCitationRegressionTests(_ConstructorCitationRegressionTestsFixture):
    #Final — Chapter 5 §5.6: duplicate citation entries fail despite valid quotation text
    def test_duplicate_marker_with_exact_quotes_still_rejected(self):
        """Reproduce S2: known markers and exact quotes cannot excuse duplicate entries."""
        value = {
            'supported': True,
            'answer': f'{self.primary} {self.counts} {self.delegation} [S1] {self.example} [S2]',
            'citations': [
                {'marker': '[S1]', 'quote': self.primary},
                {'marker': '[S1]', 'quote': self.counts},
                {'marker': '[S1]', 'quote': self.delegation},
                {'marker': '[S2]', 'quote': self.example},
            ],
        }
        for citation in value['citations']:
            index = {'[S1]': 0, '[S2]': 1}[citation['marker']]
            self.assertIn(citation['quote'], self.evidence[index].text)
        with self.assertRaises(GenerationError) as caught:
            validate_response(value, self.evidence)
        self.assertEqual(caught.exception.code, 'INVALID_CITATION')
