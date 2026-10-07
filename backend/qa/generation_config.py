"""Shared generation limits and backend-owned origin labels; models are configured
separately in the environment.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
MAX_EVIDENCE_CHUNKS = 20
MAX_CONTEXT_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 128 * 1024
GENERATION_MAX_OUTPUT_TOKENS = 4096
GENERATION_TIMEOUT_SECONDS = 60
GENERATION_MAX_RETRIES = 1
TIER_1_LABEL = 'Course-grounded • Tier 1'
TIER_2_LABEL = 'External AI • Tier 2'
