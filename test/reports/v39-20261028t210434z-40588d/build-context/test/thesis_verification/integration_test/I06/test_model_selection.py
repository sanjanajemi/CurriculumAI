"""Thesis case I06: actual assertions moved from test.backend.qa.test_model_selection."""
from test.thesis_verification.shared.qa.test_model_selection import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_model_selection import GenerationModelSelectionTests as _GenerationModelSelectionTestsFixture


class GenerationModelSelectionTests(_GenerationModelSelectionTestsFixture):
    def test_audit_failure_rolls_back_configuration(self):
        with patch('qa.model_selection.GenerationModelChange.objects.create', side_effect=DatabaseError('private database error')):
            response = self.save()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private database', str(response.content))
        self.assertFalse(GenerationConfiguration.objects.exists())
        self.assertFalse(GenerationModelChange.objects.exists())

    def test_each_tier_changes_independently_and_unchanged_tier_is_not_reaudited(self):
        response = self.save({'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-5.4-nano', 'confirm': True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-nano')
        self.assertEqual(self.save({'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'gpt-5.4-mini', 'confirm': True}).status_code, 200)
        self.assertEqual(OpenAITier1Provider().model, 'gpt-6-sol')
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-mini')
        self.assertEqual(GenerationModelChange.objects.filter(tier='TIER_1').count(), 1)
        self.assertEqual(GenerationModelChange.objects.filter(tier='TIER_2').count(), 2)
        for body in ({'tier_1_model_id': 'gpt-6-sol', 'confirm': True},
                     {'tier_1_model_id': 'gpt-6-sol', 'tier_2_model_id': 'unknown', 'confirm': True}):
            self.assertEqual(self.save(body).status_code, 400)
        self.assertEqual(OpenAITier2Provider().model, 'gpt-5.4-mini')
