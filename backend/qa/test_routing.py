"""Regression tests for the qa backend boundary.

Fixtures and provider/network mocks exercise success, failure and security
invariants without real OpenAI credit. Test names identify the individual
scenarios; isolated PostgreSQL/storage is required for database tests.
"""
from dataclasses import asdict, replace
import json
import math
from unittest.mock import patch
import uuid

from django.db import DatabaseError, connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from chat.models import Citation, Conversation, Message
from knowledge.embedding_config import EMBEDDING_MODEL_ID
from knowledge.models import DocumentChunk, KnowledgeSource
from .retrieval import RetrievedChunk, RetrievalOutcome, RetrievalStatus
from .retrieval_config import RetrievalConfig
from .routing import (FallbackReason, InvalidEvidence, RoutingOutcome, evaluate_evidence,
                      route_question, route_retrieval)
from .routing_config import DEFAULT_MIN_SIMILARITY, ROUTING_RULE_ID, RoutingConfig
from .test_retrieval import chunk, provider, source, vector


def candidate(similarity=0.9, *, chunk_id=1):
    """Construct a retrieval candidate with controlled scores and source metadata."""
    return RetrievedChunk(
        chunk_id=chunk_id, chunk_index=chunk_id - 1, text='Scala uses match and case for pattern matching.',
        source_id=uuid.UUID(int=1), source_title='Week 6', source_type='PDF',
        page_number=3, slide_number=None, locator='Page 3',
        distance=1 - similarity, similarity=similarity,
        metadata={'source': {'title': 'Week 6'}, 'locations': [{'locator': 'Page 3'}]},
    )


def result(*scores, status=RetrievalStatus.SUCCESS):
    """Construct a retrieval outcome fixture for pure evidence-routing tests."""
    return RetrievalOutcome(status=status, results=tuple(candidate(score, chunk_id=index + 1)
                                                        for index, score in enumerate(scores)),
                            message='untrusted private provider message')


class RoutingConfigurationTests(SimpleTestCase):
    """Regression scenarios for Routing Configuration Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    @override_settings(ROUTING_MIN_SIMILARITY=None)
    def test_default_is_provisional_and_centrally_defined(self):
        """Verify default is provisional and centrally defined."""
        self.assertEqual(RoutingConfig.from_settings().min_similarity, DEFAULT_MIN_SIMILARITY)
        self.assertEqual(DEFAULT_MIN_SIMILARITY, 0.70)

    @override_settings(ROUTING_MIN_SIMILARITY='0.85')
    def test_environment_string_threshold_is_parsed(self):
        """Verify environment string threshold is parsed."""
        self.assertEqual(RoutingConfig.from_settings(), RoutingConfig(min_similarity=0.85))

    def test_threshold_rejects_nonfinite_out_of_range_and_wrong_types(self):
        """Verify threshold rejects nonfinite out of range and wrong types."""
        for value in (-0.01, 1.01, float('inf'), float('nan'), True, '0.7', None, 10 ** 1000):
            with self.subTest(value_type=type(value).__name__), self.assertRaises(ValueError):
                RoutingConfig(min_similarity=value)

    def test_experimental_boundary_thresholds_are_allowed(self):
        """Verify experimental boundary thresholds are allowed."""
        self.assertEqual(RoutingConfig(min_similarity=0).min_similarity, 0)
        self.assertEqual(RoutingConfig(min_similarity=1).min_similarity, 1)

    def test_invalid_environment_setting_has_safe_fixed_error(self):
        """Verify invalid environment setting has safe fixed error."""
        for value in ('', 'private-secret', 'nan', 'inf', '-1', '2', True):
            with self.subTest(value=value), override_settings(ROUTING_MIN_SIMILARITY=value):
                with self.assertRaises(ValueError) as caught:
                    RoutingConfig.from_settings()
                self.assertEqual(str(caught.exception), 'Invalid routing configuration.')


@override_settings(ROUTING_MIN_SIMILARITY=None)
class EvidenceRoutingTests(SimpleTestCase):
    """Regression scenarios for Evidence Routing Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_supported_question_routes_to_tier1_with_only_qualifying_evidence(self):
        """Verify supported question routes to tier1 with only qualifying evidence."""
        decision = route_retrieval(result(0.9, 0.6, 0.8))
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_1)
        self.assertEqual(decision.tier, 1)
        self.assertIsNone(decision.fallback_reason)
        self.assertIsNone(decision.failure_code)
        self.assertEqual(decision.best_similarity, 0.9)
        self.assertEqual(decision.candidate_count, 3)
        self.assertEqual([row.chunk_id for row in decision.evidence], [1, 3])

    def test_threshold_is_inclusive_and_a_lower_score_is_insufficient(self):
        """Verify threshold is inclusive and a lower score is insufficient."""
        threshold = DEFAULT_MIN_SIMILARITY
        self.assertEqual(route_retrieval(result(threshold)).outcome, RoutingOutcome.TIER_1)
        self.assertEqual(route_retrieval(result(math.nextafter(threshold, 0))).outcome,
                         RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)

    def test_partially_supported_weak_chunks_do_not_sum_into_sufficiency(self):
        """Verify partially supported weak chunks do not sum into sufficiency."""
        decision = route_retrieval(result(0.69, 0.65))
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
        self.assertEqual(decision.fallback_reason, FallbackReason.INSUFFICIENT_EVIDENCE)
        self.assertEqual(decision.evidence, ())
        self.assertEqual(decision.candidate_count, 2)

    def test_unsupported_negative_scores_are_insufficient(self):
        """Verify unsupported negative scores are insufficient."""
        self.assertEqual(route_retrieval(result(-0.5, -1)).outcome,
                         RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)

    def test_success_without_candidates_is_insufficient(self):
        """Verify success without candidates is insufficient."""
        decision = route_retrieval(result())
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
        self.assertIsNone(decision.best_similarity)

    def test_no_results_is_insufficient_and_never_uses_attached_candidates(self):
        """Verify no results is insufficient and never uses attached candidates."""
        with patch('qa.routing.evaluate_evidence') as evaluate:
            decision = route_retrieval(result(1, status=RetrievalStatus.NO_RESULTS))
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
        self.assertEqual(decision.evidence, ())
        evaluate.assert_not_called()

    def test_each_empty_material_status_retains_its_original_status(self):
        """Verify each empty material status retains its original status."""
        for status in (RetrievalStatus.EMPTY_CORPUS, RetrievalStatus.NO_INDEXED_SOURCES,
                       RetrievalStatus.NO_SEARCHABLE_CHUNKS):
            with self.subTest(status=status):
                decision = route_retrieval(result(1, status=status))
                self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_EMPTY_CORPUS)
                self.assertEqual(decision.fallback_reason, FallbackReason.EMPTY_CORPUS)
                self.assertEqual(decision.retrieval_status, status)
                self.assertEqual(decision.evidence, ())

    def test_all_technical_and_input_failures_are_distinct_from_insufficiency(self):
        """Verify all technical and input failures are distinct from insufficiency."""
        failures = set(RetrievalStatus) - {RetrievalStatus.SUCCESS, RetrievalStatus.NO_RESULTS,
                    RetrievalStatus.EMPTY_CORPUS, RetrievalStatus.NO_INDEXED_SOURCES,
                    RetrievalStatus.NO_SEARCHABLE_CHUNKS}
        for status in failures:
            with self.subTest(status=status), patch('qa.routing.evaluate_evidence') as evaluate:
                decision = route_retrieval(result(1, status=status))
                self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
                self.assertEqual(decision.fallback_reason, FallbackReason.RETRIEVAL_FAILURE)
                self.assertEqual(decision.failure_code, status.value)
                self.assertEqual(decision.retrieval_status, status)
                self.assertEqual(decision.evidence, ())
                self.assertNotIn('private', decision.message)
                evaluate.assert_not_called()

    def test_unknown_or_malformed_retrieval_outcome_is_safe_failure(self):
        """Verify unknown or malformed retrieval outcome is safe failure."""
        for value in (None, {}, 'private-secret', replace(result(), status='private-secret')):
            decision = route_retrieval(value)
            self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
            self.assertEqual(decision.failure_code, 'INVALID_RETRIEVAL_RESULT')
            self.assertNotIn('private', decision.message)
            self.assertIsNone(decision.retrieval_status)

    def test_unsorted_candidates_use_the_best_score_preserving_evidence_order(self):
        """Verify unsorted candidates use the best score preserving evidence order."""
        assessment = evaluate_evidence(result(0.5, 0.95, 0.8).results)
        self.assertTrue(assessment.sufficient)
        self.assertEqual(assessment.best_similarity, 0.95)
        self.assertEqual([row.chunk_id for row in assessment.qualifying_chunks], [2, 3])

    @override_settings(ROUTING_MIN_SIMILARITY='0.85')
    def test_settings_and_explicit_experiment_config_change_the_decision(self):
        """Verify settings and explicit experiment config change the decision."""
        evidence = result(0.8)
        self.assertEqual(route_retrieval(evidence).outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
        decision = route_retrieval(evidence, config=RoutingConfig(min_similarity=0.75))
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_1)
        self.assertEqual(decision.threshold, 0.75)
        self.assertEqual(decision.rule_id, ROUTING_RULE_ID)

    def test_invalid_scores_do_not_promote_even_alongside_a_strong_chunk(self):
        """Verify invalid scores do not promote even alongside a strong chunk."""
        original = candidate()
        bad = [replace(original, similarity=value) for value in
               (float('nan'), float('inf'), 1.1, -1.1, True, '0.9', None)]
        bad.extend(replace(original, distance=value) for value in
                   (float('nan'), float('inf'), -1, 3, True, '0.1', None))
        bad.append(replace(original, similarity=0.95, distance=1))
        for row in bad:
            decision = route_retrieval(replace(result(), results=(candidate(), row)))
            self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
            self.assertEqual(decision.failure_code, 'INVALID_EVIDENCE')
            self.assertEqual(decision.evidence, ())

    def test_invalid_evidence_container_text_or_metadata_is_failure(self):
        """Verify invalid evidence container text or metadata is failure."""
        for rows in (None, {}, ('private-secret',), (replace(candidate(), text=' \n'),),
                     (replace(candidate(), metadata=None),)):
            decision = route_retrieval(replace(result(), results=rows))
            self.assertEqual(decision.failure_code, 'INVALID_EVIDENCE')
        with self.assertRaises(InvalidEvidence):
            evaluate_evidence(None)

    def test_unexpected_assessment_error_is_safe_routing_failure(self):
        """Verify unexpected assessment error is safe routing failure."""
        with patch('qa.routing.evaluate_evidence', side_effect=RuntimeError('private-secret')):
            decision = route_retrieval(result(0.9))
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'ROUTING_FAILURE')
        self.assertNotIn('private', decision.message)

    def test_evidence_metadata_is_an_independent_traceable_snapshot(self):
        """Verify evidence metadata is an independent traceable snapshot."""
        retrieved = result(0.9)
        decision = route_retrieval(retrieved)
        self.assertEqual(decision.evidence[0], retrieved.results[0])
        decision.evidence[0].metadata['locations'][0]['locator'] = 'Modified'
        self.assertEqual(retrieved.results[0].metadata['locations'][0]['locator'], 'Page 3')
        self.assertEqual(decision.evidence[0].source_id, uuid.UUID(int=1))
        self.assertEqual(decision.evidence[0].page_number, 3)

    def test_serialized_decisions_include_distinct_fallback_reason_and_no_answer(self):
        """Verify serialized decisions include distinct fallback reason and no answer."""
        outcomes = [route_retrieval(result(0.9)), route_retrieval(result(0.1)),
                    route_retrieval(result(status=RetrievalStatus.DATABASE_FAILURE)),
                    route_retrieval(result(status=RetrievalStatus.EMPTY_CORPUS))]
        self.assertEqual(len({decision.outcome for decision in outcomes}), 4)
        for decision in outcomes:
            fields = asdict(decision)
            self.assertIn('fallback_reason', fields)
            self.assertIn('tier', fields)
            self.assertNotIn('answer', fields)
            self.assertNotIn('citations', fields)
            self.assertNotIn('private', json.dumps(fields, default=str))


@override_settings(ROUTING_MIN_SIMILARITY=None)
class QuestionRoutingTests(SimpleTestCase):
    """Regression scenarios for Question Routing Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def test_wrapper_retrieves_once_and_passes_question_and_configuration_unchanged(self):
        """Verify wrapper retrieves once and passes question and configuration unchanged."""
        question = '  Explain Scala match { case x => x }.\n'
        fake = provider()
        retrieval_config = RetrievalConfig(top_k=3)
        with patch('qa.routing.retrieve', return_value=result(0.9)) as retrieve:
            decision = route_question(question, provider=fake, retrieval_config=retrieval_config)
        retrieve.assert_called_once_with(question, provider=fake, config=retrieval_config)
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_1)

    def test_invalid_routing_configuration_is_rejected_before_retrieval(self):
        """Verify invalid routing configuration is rejected before retrieval."""
        with override_settings(ROUTING_MIN_SIMILARITY='private-secret'), patch('qa.routing.retrieve') as retrieve:
            decision = route_question('Explain pattern matching.')
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'ROUTING_CONFIGURATION')
        self.assertIsNone(decision.threshold)
        retrieve.assert_not_called()
        self.assertEqual(route_retrieval(result(1), config=object()).failure_code, 'ROUTING_CONFIGURATION')

    def test_unexpected_retrieval_exception_is_safe_failure(self):
        """Verify unexpected retrieval exception is safe failure."""
        with patch('qa.routing.retrieve', side_effect=RuntimeError('private SQL key and question')):
            decision = route_question('Explain Scala.')
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'UNEXPECTED_RETRIEVAL_FAILURE')
        self.assertNotIn('private', decision.message)

    def test_process_interruption_is_not_swallowed_as_a_decision(self):
        """Verify process interruption is not swallowed as a decision."""
        with patch('qa.routing.retrieve', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            route_question('Explain Scala.')


@override_settings(ROUTING_MIN_SIMILARITY=None, RETRIEVAL_TOP_K=None, RETRIEVAL_MAX_DISTANCE='')
class RoutingIntegrationTests(TestCase):
    """Regression scenarios for Routing Integration Tests.
    
    Use isolated fixture data and mocked external dependencies. Assertions
    cover the behaviour named by each test, including rejected failure paths.
    """
    def setUp(self):
        """Prepare isolated RoutingIntegrationTests fixtures for repeatable regression
        checks.
        """
        self.sdk_patch = patch('knowledge.embeddings.openai_provider.OpenAI',
                               side_effect=AssertionError('Real OpenAI is forbidden in routing tests.'))
        self.sdk = self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)
        self.fake = provider()

    def route(self, question='What is pattern matching in Scala?', **kwargs):
        """Obtain a routing decision using controlled fixtures and a mocked embedding
        provider.
        """
        return route_question(question, provider=self.fake, **kwargs)

    def test_supported_question_through_pgvector_routes_tier1_with_location(self):
        """Verify supported question through pgvector routes tier1 with location."""
        expected = chunk(source(source_type='PPTX'), slide_number=4, locator='Slide 4')
        decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_1)
        self.assertEqual(decision.evidence[0].chunk_id, expected.pk)
        self.assertEqual(decision.evidence[0].slide_number, 4)
        self.fake.embed_batch.assert_called_once()

    def test_partially_supported_question_through_pgvector_is_insufficient(self):
        """Verify partially supported question through pgvector is insufficient."""
        chunk(source(), values=vector(0.5, math.sqrt(0.75)))
        self.assertEqual(self.route('Compare pattern matching and macros.').outcome,
                         RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)

    def test_unsupported_question_through_pgvector_is_insufficient(self):
        """Verify unsupported question through pgvector is insufficient."""
        chunk(source(), values=vector(-1, 0))
        self.assertEqual(self.route('Explain bread fermentation.').outcome,
                         RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)

    def test_empty_corpus_routes_empty_without_provider_calls(self):
        """Verify empty corpus routes empty without provider calls."""
        decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_EMPTY_CORPUS)
        self.assertEqual(decision.retrieval_status, RetrievalStatus.EMPTY_CORPUS)
        self.fake.embed_batch.assert_not_called()
        self.sdk.assert_not_called()

    def test_non_indexed_sources_route_empty_even_with_matching_vectors(self):
        """Verify non indexed sources route empty even with matching vectors."""
        for status in KnowledgeSource.Status.values:
            if status != 'INDEXED':
                chunk(source(status=status))
        decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_EMPTY_CORPUS)
        self.assertEqual(decision.retrieval_status, RetrievalStatus.NO_INDEXED_SOURCES)
        self.fake.embed_batch.assert_not_called()

    def test_indexed_but_unembedded_material_routes_empty(self):
        """Verify indexed but unembedded material routes empty."""
        DocumentChunk.objects.create(source=source(), chunk_index=0, text='Scala material')
        decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_EMPTY_CORPUS)
        self.assertEqual(decision.retrieval_status, RetrievalStatus.NO_SEARCHABLE_CHUNKS)
        self.fake.embed_batch.assert_not_called()

    def test_provider_failure_routes_failure_not_insufficient(self):
        """Verify provider failure routes failure not insufficient."""
        chunk(source())
        self.fake.embed_batch.side_effect = TimeoutError('private-secret')
        decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'EMBEDDING_FAILURE')

    def test_database_retrieval_failure_routes_failure_not_insufficient(self):
        """Verify database retrieval failure routes failure not insufficient."""
        chunk(source())
        with patch('qa.retrieval._search', side_effect=DatabaseError('private SQL credentials')):
            decision = self.route()
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'DATABASE_FAILURE')

    @override_settings(OPENAI_API_KEY='', EMBEDDING_MODEL=EMBEDDING_MODEL_ID)
    def test_missing_embedding_configuration_routes_failure(self):
        """Verify missing embedding configuration routes failure."""
        chunk(source())
        decision = route_question('Explain Scala pattern matching.')
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'CONFIGURATION_ERROR')
        self.sdk.assert_not_called()

    def test_live_score_threshold_override_and_retrieval_cutoff_have_distinct_effects(self):
        """Verify live score threshold override and retrieval cutoff have distinct effects."""
        chunk(source(), values=vector(0.75, math.sqrt(1 - 0.75 ** 2)))
        self.assertEqual(self.route().outcome, RoutingOutcome.TIER_1)
        with override_settings(ROUTING_MIN_SIMILARITY='0.8'):
            self.assertEqual(self.route().outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)
        decision = self.route(retrieval_config=RetrievalConfig(max_distance=0.1))
        self.assertEqual(decision.retrieval_status, RetrievalStatus.NO_RESULTS)
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_INSUFFICIENT_EVIDENCE)

    def test_routing_never_writes_chunks_chats_citations_or_decisions(self):
        """Verify routing never writes chunks chats citations or decisions."""
        chunk(source())
        before = list(DocumentChunk.objects.values())
        with CaptureQueriesContext(connection) as captured:
            self.assertEqual(self.route().outcome, RoutingOutcome.TIER_1)
        self.assertEqual(list(DocumentChunk.objects.values()), before)
        self.assertEqual(KnowledgeSource.objects.count(), 1)
        self.assertEqual((Conversation.objects.count(), Message.objects.count(), Citation.objects.count()), (0, 0, 0))
        self.assertFalse(any(query['sql'].lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))
                             for query in captured.captured_queries))
        self.sdk.assert_not_called()

    def test_invalid_question_retains_input_failure_for_future_api_validation(self):
        """Verify invalid question retains input failure for future api validation."""
        decision = self.route(' \n\t')
        self.assertEqual(decision.outcome, RoutingOutcome.TIER_2_RETRIEVAL_FAILURE)
        self.assertEqual(decision.failure_code, 'INVALID_QUERY')
        self.fake.embed_batch.assert_not_called()
