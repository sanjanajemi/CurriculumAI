"""Exercise budget boundaries in temporary ledgers, making zero HTTP requests."""
import json
from pathlib import Path
import tempfile
from test.helpers import live_budget
from knowledge.embeddings import openai_provider as embeddings
from qa.generation import openai_provider as generation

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
finally:
    live_budget.LEDGER = original
print('All five request-budget boundaries passed; SDK retries=0; HTTP requests=0.')
