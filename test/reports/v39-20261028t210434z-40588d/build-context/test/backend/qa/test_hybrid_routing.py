"""Additional regression assertions; thesis methods were permanently moved."""
from test.thesis_verification.shared.qa.test_hybrid_routing import *  # noqa: F401,F403
from test.thesis_verification.shared.qa.test_hybrid_routing import HybridRoutingTests as _HybridRoutingTestsFixture


class HybridRoutingTests(_HybridRoutingTestsFixture):
    def test_fully_supported_multipart_question_is_accepted(self):
        """Both requested definitions can remain Tier 1 with their own valid citations."""
        value = {'supported': True,
                 'answer': 'val cannot be reassigned. [S1] var can be reassigned. [S2]',
                 'citations': [{'marker': f'[S{i + 1}]', 'quote': self.rows[i].text} for i in (0, 1)]}
        response, _, _, grounded, external = self.ask('Explain both val and var.', value)
        self.assertEqual(response.result.tier, 'TIER_1')
        self.assertEqual([c.chunk_id for c in response.result.citations],
                         [self.rows[0].pk, self.rows[1].pk])
        instructions = grounded.generate.call_args.args[0].instructions
        self.assertIn('EVERY SUBSTANTIVE PART', instructions)
        self.assertIn('ALL its substantive parts', instructions)
        external.generate.assert_not_called()

    def test_normal_top_five_preserve_cosine_order_without_a_floor(self):
        """Mixed scores, including a negative fifth candidate, survive in retrieval order."""
        for row, score in zip(self.rows, (.95, .69, .45, .322, -.10)):
            DocumentChunk.objects.filter(pk=row.pk).update(
                embedding=vector(score, math.sqrt(1 - score ** 2)))
        chunk(self.material, index=5, values=vector(-.20, math.sqrt(.96)), text='Outside top five.')
        response, _, _, grounded, _ = self.ask('Explain filtering.', self.supported())
        self.assertEqual(response.result.tier, 'TIER_1')
        evidence = json.loads(grounded.generate.call_args.args[0].input)['evidence']
        self.assertEqual([e['text'] for e in evidence], [row.text for row in self.rows])
        self.assertEqual([e['marker'] for e in evidence], [f'[S{i}]' for i in range(1, 6)])

    def test_invalid_output_never_persists_as_tier1_and_recovers_with_technical_reason(self):
        """Strict rejection remains intact; a separately generated Tier 2 answer may be saved."""
        text = 'def inc() {\n    value = value + 1\n}\nFirst. Middle. Last.'
        self.rows[0].text = text
        self.rows[0].save(update_fields=['text'])
        invalid = (
            (payload(quote='def inc() {\nvalue = value + 1\n}'), 'INVALID_CITATION'),
            (payload(quote='First. Last.'), 'INVALID_CITATION'),
            (payload(quote='A reconstructed explanation.'), 'INVALID_CITATION'),
            (payload('Invented reference. [S6]', marker='[S6]', quote=text), 'INVALID_CITATION'),
            ({'supported': True, 'answer': 'Missing citations.'}, 'INVALID_RESPONSE'),
        )
        for index, (value, code) in enumerate(invalid):
            with self.subTest(code=code, value=value):
                response, conversation, _, grounded, external = self.ask(
                    'Explain the example.', value, authenticated=True)
                self.assertEqual(response.result.status, FallbackStatus.SUCCESS)
                reason = FallbackReason.CITATION_VALIDATION_FAILURE if code == 'INVALID_CITATION' else FallbackReason.RESPONSE_VALIDATION_FAILURE
                self.assertEqual(response.result.fallback_reason, reason)
                self.assertEqual(response.result.tier, 'TIER_2')
                self.assertEqual(grounded.generate.call_count, 2 if index < 3 else 1)
                external.generate.assert_called_once()
                self.assertEqual(conversation.messages.count(), 2)
                self.assertFalse(conversation.messages.filter(role=Message.Role.ASSISTANT, tier='TIER_1').exists())
        self.assertFalse(Citation.objects.exists())

    def test_generation_provider_failure_is_not_evidence_insufficiency(self):
        """Do not invoke Tier 2 or expose provider exception details after failed assessment."""
        grounded = Mock(generate=Mock(side_effect=RuntimeError('private provider detail')))
        response, _, _, _, external = self.ask('Explain filtering.', self.supported(), grounded=grounded)
        self.assertEqual(response.result.status, FallbackStatus.FAILURE)
        self.assertEqual(response.result.error_code, 'PROVIDER_FAILURE')
        self.assertIsNone(response.result.fallback_reason)
        self.assertEqual(response.result.message, FRIENDLY_ERROR)
        external.generate.assert_not_called()

    def test_stale_evidence_is_not_relabelled_as_insufficient(self):
        """Eligibility changes during generation invalidate a previously supported answer."""
        def change_status(prompt):
            """Simulate an administrator removing eligibility while the provider runs."""
            KnowledgeSource.objects.filter(pk=self.material.pk).update(status='PENDING_DELETION')
            return self.supported()

        response, _, _, _, external = self.ask(
            'Explain filtering.', self.supported(), grounded=Mock(generate=Mock(side_effect=change_status)))
        self.assertEqual(response.result.status, FallbackStatus.SUCCESS)
        self.assertEqual(response.result.fallback_reason, FallbackReason.SOURCE_VERIFICATION_FAILURE)
        self.assertEqual(response.result.tier, 'TIER_2')
        external.generate.assert_called_once()

    def test_citation_write_failure_rolls_back_assistant_without_external_retry(self):
        """Atomic encrypted persistence cannot leave an uncited answer or generate another."""
        with patch('qa.generation.service.Citation.objects.bulk_create',
                   side_effect=DatabaseError('private database detail')):
            response, conversation, _, _, external = self.ask(
                'Explain filtering.', self.supported(), authenticated=True)
        self.assertEqual(response.result.status, FallbackStatus.FAILURE)
        self.assertEqual(response.result.error_code, 'STORAGE_FAILURE')
        self.assertIsNone(response.result.fallback_reason)
        self.assertEqual(conversation.messages.count(), 1)
        self.assertFalse(Citation.objects.exists())
        external.generate.assert_not_called()

    def test_retrieval_failure_keeps_technical_reason(self):
        """Embedding failure bypasses support assessment and keeps the retrieval notice."""
        embed = embedding_provider()
        embed.embed_batch.side_effect = RuntimeError('private embedding detail')
        response, _, _, grounded, external = self.ask('Explain filtering.', self.supported(), embed=embed)
        self.assertEqual(response.result.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
        self.assertEqual(response.result.explanation, NOTICES[FallbackReason.RETRIEVAL_FAILURE])
        grounded.generate.assert_not_called()
        external.generate.assert_called_once()

    def test_guest_and_student_share_policy_and_student_persists_exactly_once(self):
        """The same evidence/prompt governs both audiences; only students write encrypted turns."""
        for value in (self.supported(), {'supported': False, 'answer': 'Part missing.', 'citations': []}):
            with self.subTest(supported=value['supported']):
                before = (Conversation.objects.count(), Message.objects.count(), Citation.objects.count())
                guest, _, _, guest_model, _ = self.ask('Explain filtering.', value)
                self.assertEqual(before, (Conversation.objects.count(), Message.objects.count(),
                                          Citation.objects.count()))
                student, conversation, embed, student_model, external = self.ask(
                    'Explain filtering.', value, authenticated=True)
                self.assertEqual(guest.result.tier, student.result.tier)
                self.assertEqual(guest.result.citations, student.result.citations)
                self.assertEqual(guest_model.generate.call_args.args[0], student_model.generate.call_args.args[0])
                self.assertEqual(getattr(guest.result, 'fallback_reason', None),
                                 getattr(student.result, 'fallback_reason', None))
                turns = list(conversation.messages.order_by('sequence'))
                self.assertEqual([turn.role for turn in turns], [Message.Role.STUDENT, Message.Role.ASSISTANT])
                self.assertEqual(message_content(turns[0]), 'Explain filtering.')
                self.assertEqual(message_content(turns[1]), student.result.answer)
                self.assertNotIn(b'Explain filtering.', bytes(turns[0].content_ciphertext))
                self.assertNotIn(student.result.answer.encode(), bytes(turns[1].content_ciphertext))
                self.assertEqual(turns[1].tier, student.result.tier)
                self.assertEqual(turns[1].fallback_reason,
                                 '' if value['supported'] else FallbackReason.INSUFFICIENT_EVIDENCE)
                self.assertEqual(turns[1].citations.count(), 1 if value['supported'] else 0)
                retry = answer_question(
                    'Explain filtering.', user=self.student, conversation_id=conversation.pk,
                    student_message_id=student.student_message_id, embedding_provider=embed,
                    tier1_provider=student_model, tier2_provider=external)
                self.assertEqual(retry.result.status, FallbackStatus.FAILURE)
                self.assertEqual(retry.result.error_code, 'STALE_CONVERSATION')
                self.assertEqual(conversation.messages.count(), 2)
                embed.embed_batch.assert_called_once()
                student_model.generate.assert_called_once()
                if value['supported']:
                    external.generate.assert_not_called()
                else:
                    external.generate.assert_called_once()
