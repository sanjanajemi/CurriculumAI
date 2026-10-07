"""One embedding model/dimension contract plus bounded provider and database batches.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
EMBEDDING_MODEL_ID = 'text-embedding-3-small'
EMBEDDING_DIMENSIONS = 1536
EMBEDDING_BATCH_SIZE = 32
EMBEDDING_WRITE_BATCH_SIZE = 100
# UTF-8 bytes conservatively bound byte-level BPE tokens, without a tokenizer.
# 32 * 8191 is also below the provider's 300,000-token request limit.
EMBEDDING_MAX_INPUT_BYTES = 8191
EMBEDDING_MAX_CHUNKS_PER_CALL = 2000
EMBEDDING_TIMEOUT_SECONDS = 30
EMBEDDING_MAX_RETRIES = 2
