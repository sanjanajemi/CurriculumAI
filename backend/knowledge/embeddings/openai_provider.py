"""OpenAI embedding SDK adapter; keys stay in backend memory and SDK errors become fixed
domain errors.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.conf import settings
from openai import OpenAI

from ..embedding_config import (
    EMBEDDING_BATCH_SIZE, EMBEDDING_DIMENSIONS, EMBEDDING_MAX_RETRIES,
    EMBEDDING_MODEL_ID, EMBEDDING_TIMEOUT_SECONDS,
)
from .common import EmbeddingError, validate_text, validate_vectors


class OpenAIEmbeddingProvider:
    """SDK adapter for the single supported embedding model and fixed dimension.
    
    Keys remain backend-only. Provider indices are validated/reordered before vectors
    can cross the business-service boundary.
    """
    def __init__(self):
        """Require the configured supported embedding model and a nonblank backend key;
        never include either secret in errors.
        """
        model = getattr(settings, 'EMBEDDING_MODEL', '')
        key = getattr(settings, 'OPENAI_API_KEY', '')
        if (not isinstance(model, str) or model.strip() != EMBEDDING_MODEL_ID
                or not isinstance(key, str) or not key.strip()):
            raise EmbeddingError('CONFIGURATION')
        self.model, self._api_key = model.strip(), key.strip()

    def embed_batch(self, texts):
        """Submit bounded inputs to the fixed OpenAI endpoint, reorder by provider index
        and independently validate every returned vector.
        """
        if not isinstance(texts, (list, tuple)) or not 1 <= len(texts) <= EMBEDDING_BATCH_SIZE:
            raise EmbeddingError('CHUNK_LIMIT')
        for text in texts:
            validate_text(text)
        try:
            # Explicit endpoint avoids environment-controlled alternate base URLs.
            # A context manager closes HTTP connections on both success and failure.
            with OpenAI(api_key=self._api_key, base_url='https://api.openai.com/v1',
                        timeout=EMBEDDING_TIMEOUT_SECONDS, max_retries=EMBEDDING_MAX_RETRIES) as client:
                response = client.embeddings.create(
                    model=self.model, input=list(texts), dimensions=EMBEDDING_DIMENSIONS,
                    encoding_format='float',
                )
        except Exception:
            # Do not log/chain SDK exceptions: they can contain request/provider details.
            raise EmbeddingError('PROVIDER_FAILED') from None
        try:
            if response.model != self.model or len(response.data) != len(texts):
                raise EmbeddingError('INVALID_RESPONSE')
            ordered = [None] * len(texts)
            for item in response.data:
                if (type(item.index) is not int or not 0 <= item.index < len(texts)
                        or ordered[item.index] is not None):
                    raise EmbeddingError('INVALID_RESPONSE')
                ordered[item.index] = item.embedding
            return validate_vectors(ordered, len(texts))
        except EmbeddingError:
            raise
        except Exception:
            raise EmbeddingError('INVALID_RESPONSE') from None
