"""Test-runtime instrumentation around REAL SDK HTTP requests; never fabricates output.

Installed only in separately approved disposable API/worker processes. SDK retries
are explicitly zero. A flock-protected shared ledger limits all HTTP attempts and
records only classifications, model IDs, status codes, request IDs and token usage.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path

# Explicit supplemental approval on 2026-10-28; inherited attempts remain counted.
LIMITS = {'document_embedding': 3, 'query_embedding': 4, 'tier_1': 6, 'tier_2': 3, 'qa_submission': 4}
LEDGER = Path('/tmp/verify39-media/provider-budget.json')


@contextmanager
def locked():
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open('a+', encoding='utf-8') as output:
        fcntl.flock(output.fileno(), fcntl.LOCK_EX)
        output.seek(0)
        raw = output.read()
        data = json.loads(raw) if raw else {'limits': LIMITS, 'counts': {k: 0 for k in LIMITS},
                                           'sdk_retries': 0, 'stopped': False, 'attempts': []}
        try:
            yield data
        finally:
            output.seek(0)
            output.truncate()
            json.dump(data, output, indent=2)
            output.flush()
            fcntl.flock(output.fileno(), fcntl.LOCK_UN)


def reserve(kind, model=None):
    with locked() as data:
        if data['stopped'] or data['counts'][kind] >= LIMITS[kind]:
            data['stopped'] = True
            raise RuntimeError('Approved verification request budget exhausted; no request sent.')
        data['counts'][kind] += 1
        number = len(data['attempts'])
        data['attempts'].append({'number': number, 'kind': kind, 'model': model,
                                 'started_utc': datetime.now(timezone.utc).isoformat()})
        return number


def install():
    import httpx2 as httpx
    from knowledge.embeddings import openai_provider as embeddings
    from qa.generation import openai_provider as generation
    from qa.fallback.openai_provider import OpenAITier2Provider
    tier_1_schema = generation.OpenAITier1Provider.schema_name
    tier_2_schema = OpenAITier2Provider.schema_name
    # Runtime-only overrides in this test image; normal modules/settings are untouched.
    embeddings.EMBEDDING_MAX_RETRIES = 0
    generation.GENERATION_MAX_RETRIES = 0
    real_send = httpx.Client.send

    def metered_send(client, request, *args, **kwargs):
        if request.url.host != 'api.openai.com' or request.url.scheme != 'https':
            raise RuntimeError('Only the approved OpenAI HTTPS destination is allowed.')
        body = json.loads(request.content)
        if request.url.path.endswith('/embeddings'):
            from qa.diagnostics import _current
            kind = 'query_embedding' if _current.get() is not None else 'document_embedding'
        elif request.url.path.endswith('/responses'):
            name = body.get('text', {}).get('format', {}).get('name')
            if name not in {tier_1_schema, tier_2_schema}:
                raise RuntimeError('Unknown generation request; no request sent.')
            kind = 'tier_2' if name == tier_2_schema else 'tier_1'
        else:
            raise RuntimeError('Unapproved provider endpoint; no request sent.')
        number = reserve(kind, body.get('model'))
        try:
            response = real_send(client, request, *args, **kwargs)
            response.read()
            try:
                envelope = response.json()
                usage = envelope.get('usage')
                provider_model = envelope.get('model')
                provider_error = envelope.get('error', {})
                error_code = provider_error.get('code') if isinstance(provider_error, dict) else None
            except (ValueError, AttributeError):
                usage = provider_model = error_code = None
            with locked() as data:
                data['attempts'][number].update({'http_status': response.status_code,
                    'provider_request_id': response.headers.get('x-request-id'),
                    'provider_model': provider_model if isinstance(provider_model, str) else None,
                    'provider_error_code': error_code if error_code in {'insufficient_quota', 'invalid_api_key',
                        'model_not_found', 'rate_limit_exceeded', 'unsupported_parameter', 'invalid_json_schema'} else None,
                    'usage': usage if isinstance(usage, dict) else None,
                    'finished_utc': datetime.now(timezone.utc).isoformat()})
            return response
        except Exception as error:
            with locked() as data:
                data['attempts'][number]['transport_error_class'] = type(error).__name__
            raise
    httpx.Client.send = metered_send


class BudgetMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == '/api/qa/answer/' and request.method == 'POST':
            from django.http import JsonResponse
            try:
                reserve('qa_submission')
            except RuntimeError:
                return JsonResponse({'detail': 'Approved verification budget exhausted.'}, status=503)
        return self.get_response(request)
