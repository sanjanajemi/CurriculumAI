"""Exercise budget boundaries in temporary ledgers, making zero HTTP requests."""
import json
from pathlib import Path
import tempfile
from test.helpers import live_budget
from knowledge.embeddings import openai_provider as embeddings
from qa.generation import openai_provider as generation
from qa.fallback.openai_provider import OpenAITier2Provider
import httpx2

assert embeddings.EMBEDDING_MAX_RETRIES == 0
assert generation.GENERATION_MAX_RETRIES == 0
original = live_budget.LEDGER
try:
    with tempfile.TemporaryDirectory() as temporary:
        for kind, limit in live_budget.LIMITS.items():
            live_budget.LEDGER = Path(temporary) / (kind + '.json')
            for _ in range(limit):
                live_budget.reserve(kind)
            try:
                live_budget.reserve(kind)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Budget limit did not stop an excess attempt.')
            data = json.loads(live_budget.LEDGER.read_text())
            assert data['counts'][kind] == limit and data['stopped']
        live_budget.LEDGER = Path(temporary) / 'mock-transport.json'
        transport = httpx2.MockTransport(lambda request: httpx2.Response(200,
            json={'model': 'text-embedding-3-small', 'usage': {'prompt_tokens': 1, 'total_tokens': 1}}))
        with httpx2.Client(transport=transport) as client:
            response = client.post('https://api.openai.com/v1/embeddings',
                                   json={'model': 'text-embedding-3-small', 'input': ['synthetic']})
            assert response.status_code == 200
            for schema in (generation.OpenAITier1Provider.schema_name, OpenAITier2Provider.schema_name):
                response = client.post('https://api.openai.com/v1/responses',
                    json={'model': 'gpt-6-luna', 'text': {'format': {'name': schema}}})
                assert response.status_code == 200
        observed = json.loads(live_budget.LEDGER.read_text())
        assert observed['counts']['document_embedding'] == 1
        assert observed['counts']['tier_1'] == 1 and observed['counts']['tier_2'] == 1
        assert observed['attempts'][0]['usage']['total_tokens'] == 1
finally:
    live_budget.LEDGER = original
print('All five budget boundaries and mocked transport accounting passed; SDK retries=0; external requests=0.')
