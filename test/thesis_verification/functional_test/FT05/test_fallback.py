"""Thesis case FT05: actual assertions moved from test.backend.qa.test_fallback."""
from test.thesis_verification.shared.qa.test_fallback import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_fallback import RoutedAnswerTests as _RoutedAnswerTestsFixture


class RoutedAnswerTests(_RoutedAnswerTestsFixture):
    def test_actual_empty_corpus_routes_to_external_without_embedding_call(self):
        embed = embedding_provider()
        route = route_question(QUESTION, provider=embed)
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier2_provider=external)
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.EMPTY_CORPUS)
        embed.embed_batch.assert_not_called()
        external.generate.assert_called_once()

    def test_tier1_declared_insufficient_support_attempts_external_once_and_persists_tier2(self):
        chunk(source())
        route = route_question(QUESTION, provider=embedding_provider())
        user = get_user_model().objects.create_user(email='student@example.com', password='test-password-334')
        conversation = create_conversation(user)
        append_student_message(user, conversation.pk, QUESTION)
        grounded = Mock(generate=Mock(return_value={'supported': False, 'answer': 'Not covered.', 'citations': []}))
        external = provider()
        result = generate_routed_answer(QUESTION, route, tier1_provider=grounded, tier2_provider=external,
                                        user=user, conversation_id=conversation.pk)
        self.assertEqual(result.status, FallbackStatus.SUCCESS)
        self.assertEqual(result.fallback_reason, FallbackReason.INSUFFICIENT_EVIDENCE)
        self.assertEqual(Message.objects.count(), 2)
        self.assertEqual(Message.objects.get(pk=result.assistant_message_id).tier, 'TIER_2')
        self.assertFalse(Citation.objects.exists())
        grounded.generate.assert_called_once()
        external.generate.assert_called_once()
