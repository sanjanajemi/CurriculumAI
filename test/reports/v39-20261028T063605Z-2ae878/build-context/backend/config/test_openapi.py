"""Documentation contract tests with no database, SMTP or OpenAI access.

These tests verify route coverage and public schemas rather than changing or
retesting the business algorithms behind the documented operations.
"""
import re
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework.test import APIClient


@override_settings(ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class OpenAPITests(SimpleTestCase):
    """Ensure documentation is complete, safe, useful and compatible with sessions."""

    @classmethod
    def setUpClass(cls):
        """Generate once under SimpleTestCase's database-access prohibition."""
        super().setUpClass()
        with patch('knowledge.embeddings.openai_provider.OpenAI') as embeddings, \
                patch('qa.generation.openai_provider.OpenAI') as chat, \
                patch('django.core.mail.send_mail') as mail:
            cls.schema = SchemaGenerator().get_schema(public=True)
            embeddings.assert_not_called()
            chat.assert_not_called()
            mail.assert_not_called()
        cls.schemas = cls.schema['components']['schemas']

    def properties(self, name):
        """Read a named component's documented field contract."""
        return self.schemas[name]['properties']

    def test_schema_valid_and_metadata(self):
        """Validate OpenAPI itself and the requested professional metadata."""
        validate_schema(self.schema)
        self.assertEqual(self.schema['info']['title'], 'CurriculumAI API')
        self.assertEqual(self.schema['info']['version'], '1.0.0')
        self.assertIn('session', self.schema['info']['description'].lower())

    def test_every_existing_rest_method_is_documented(self):
        """Compare live URL registrations and view methods with generated operations."""
        documented = set()
        for path, methods in self.schema['paths'].items():
            for method in methods:
                documented.add((path, method))
        expected = set()

        def visit(patterns, prefix=''):
            """Walk only URL metadata; never dispatch application requests."""
            for pattern in patterns:
                route = prefix + str(pattern.pattern)
                if isinstance(pattern, URLResolver):
                    visit(pattern.url_patterns, route)
                elif isinstance(pattern, URLPattern) and route.startswith('api/'):
                    view = getattr(pattern.callback, 'cls', None)
                    if view is None or route in ('api/schema/', 'api/docs/'):
                        continue
                    path = '/' + re.sub(r'<(?:[^:>]+:)?([^>]+)>', r'{\1}', route)
                    for method in ('get', 'post', 'patch', 'put', 'delete'):
                        if hasattr(view, method):
                            expected.add((path, method))
        visit(get_resolver().url_patterns)
        self.assertEqual(documented, expected)
        self.assertEqual(len(documented), 45)
        self.assertIn(('/api/qa/admin/model-configuration/', 'get'), documented)
        self.assertIn(('/api/qa/admin/model-configuration/', 'patch'), documented)
        for action in ('archive', 'restore'):
            self.assertIn((f'/api/chat/conversations/{{conversation_id}}/{action}/', 'post'), documented)

    def test_all_operations_have_role_and_unique_identifier(self):
        """Role information is explicit; operation identifiers are stable and unique."""
        identifiers = []
        for path in self.schema['paths'].values():
            for operation in path.values():
                self.assertIn('x-access-role', operation)
                self.assertTrue(operation['summary'])
                identifiers.append(operation['operationId'])
        self.assertEqual(len(identifiers), len(set(identifiers)))

    def test_cookie_authentication_and_guest_alternative(self):
        """Document browser-managed Django sessions without a bearer/JWT scheme."""
        schemes = self.schema['components']['securitySchemes']
        self.assertEqual(set(schemes), {'cookieAuth'})
        self.assertEqual(schemes['cookieAuth']['in'], 'cookie')
        self.assertNotIn('security', self.schema['paths']['/api/auth/login/']['post'])
        self.assertEqual(self.schema['paths']['/api/qa/answer/']['post']['security'], [{'cookieAuth': []}, {}])
        self.assertEqual(self.schema['paths']['/api/knowledge/sources/']['get']['security'], [{'cookieAuth': []}])

    def test_every_mutation_documents_csrf(self):
        """Even public registration/login and guest QA require CSRF headers."""
        for path, methods in self.schema['paths'].items():
            for method, operation in methods.items():
                if method in ('post', 'patch', 'delete', 'put'):
                    with self.subTest(path=path, method=method):
                        header = next(p for p in operation['parameters'] if p['name'] == 'X-CSRFToken')
                        self.assertTrue(header['required'])
                        self.assertEqual(header['in'], 'header')

    def test_reset_proof_is_documented_only_in_post_bodies(self):
        """Documentation must not encourage reset credentials in access-loggable URLs."""
        for path in ('/api/auth/password-reset/validate/', '/api/auth/password-reset/confirm/'):
            methods = self.schema['paths'][path]
            self.assertEqual(set(methods), {'post'})
            operation = methods['post']
            self.assertIn('application/json', operation['requestBody']['content'])
            self.assertFalse(any(parameter['in'] in ('query', 'path')
                                 and parameter['name'] in ('uid', 'token')
                                 for parameter in operation.get('parameters', [])))

    def test_binary_upload_and_safe_source_outputs(self):
        """Upload is one binary file; source responses contain no storage paths."""
        content = self.schema['paths']['/api/knowledge/sources/upload/']['post']['requestBody']['content']
        self.assertEqual(set(content), {'multipart/form-data'})
        self.assertEqual(self.properties('FileSourceRequest')['file']['format'], 'binary')
        self.assertNotIn('file', self.properties('KnowledgeSource'))
        self.assertNotIn('uploaded_by', self.properties('KnowledgeSource'))
        self.assertIn('distinct_user_count', self.properties('KnowledgeSourceUsage'))
        self.assertIn('conversation_count', self.properties('KnowledgeSourceUsage'))
        self.assertIn({'type': 'string', 'enum': ['']}, self.properties('KnowledgeSource')['source_url']['oneOf'])

    def test_pagination_matches_existing_response(self):
        """Every existing paginated collection has count/links/results, not a bare array."""
        for name in ('StudentStatusPage', 'ConversationPage', 'MessagePage', 'KnowledgeSourcePage'):
            self.assertEqual(set(self.properties(name)), {'count', 'next', 'previous', 'results'})

    def test_tier_contracts_and_fallback_reasons(self):
        """Tier 1 cites course evidence; Tier 2 cannot carry course citations."""
        self.assertEqual(self.properties('Tier1Answer')['citations']['minItems'], 1)
        self.assertEqual(self.properties('Tier2Answer')['citations']['maxItems'], 0)
        self.assertEqual(self.properties('Tier1Answer')['fallback_reason']['enum'], [None])
        self.assertEqual(set(self.schemas['FallbackReasonEnum']['enum']), {
            'INSUFFICIENT_EVIDENCE', 'RETRIEVAL_FAILURE', 'EMPTY_CORPUS',
            'CITATION_VALIDATION_FAILURE', 'RESPONSE_VALIDATION_FAILURE', 'SOURCE_VERIFICATION_FAILURE',
        })
        answer = self.schemas['Answer']
        self.assertEqual(answer['discriminator']['propertyName'], 'tier')
        self.assertEqual(set(answer['discriminator']['mapping']), {'TIER_1', 'TIER_2'})

    def test_passwords_are_write_only_and_sensitive_storage_is_absent(self):
        """Password widgets are input-only; no secret or ciphertext storage contracts leak."""
        for name, schema in self.schemas.items():
            for field_name, field in schema.get('properties', {}).items():
                self.assertNotIn('ciphertext', field_name)
                self.assertNotIn(field_name, ('api_key', 'encryption_key', 'file_path'))
                if field_name in ('password', 'password_confirm', 'current_password'):
                    self.assertTrue(field['writeOnly'], (name, field_name))
                    self.assertEqual(field['format'], 'password')

    def test_blank_lifecycle_values_and_safe_failure_contract(self):
        """Initial queued stages and student-message tiers legitimately contain empty text."""
        for name, field in (('KnowledgeSource', 'current_stage'), ('KnowledgeSourceUsage', 'failed_stage'),
                            ('Message', 'tier'), ('Message', 'fallback_reason')):
            self.assertIn({'type': 'string', 'enum': ['']}, self.properties(name)[field]['oneOf'])
        for name in ('answer', 'tier'):
            self.assertEqual(self.properties('AnswerFailure')[name]['enum'], [None])
        self.assertEqual(self.properties('AnswerFailure')['citations']['maxItems'], 0)

    def test_schema_endpoint_is_public_and_database_free(self):
        """A guest can request JSON OpenAPI without accessing application records."""
        response = APIClient().get('/api/schema/', HTTP_ACCEPT='application/vnd.oai.openapi+json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()['paths']), set(self.schema['paths']))

    def test_swagger_page_local_assets_and_fresh_csrf(self):
        """Swagger renders locally and fetches fresh CSRF instead of persisting credentials."""
        response = APIClient().get('/api/docs/')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('drf_spectacular_sidecar/swagger-ui-dist/swagger-ui-bundle.js', html)
        self.assertIn("fetch('/api/auth/csrf/'", html)
        self.assertIn("request.headers['X-CSRFToken'] = body.csrfToken", html)
        self.assertIn('persistAuthorization: false', html)
        self.assertIn('target.origin !== window.location.origin', html)
        self.assertNotIn('cdn.jsdelivr.net', html)
