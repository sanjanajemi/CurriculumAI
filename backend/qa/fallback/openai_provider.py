"""Tier 2 schema name over the shared JSON transport; tier-specific validation remains in
its own service.

Belongs to qa; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from ..generation.openai_provider import OpenAIJSONProvider


class OpenAITier2Provider(OpenAIJSONProvider):
    """External-answer schema name over the shared JSON transport.
    
    The Tier 2 service supplies general-knowledge instructions and rejects course
    markers.
    """
    schema_name = 'external_answer'
