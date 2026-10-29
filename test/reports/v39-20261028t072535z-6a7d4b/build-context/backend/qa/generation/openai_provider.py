"""Shared Responses JSON adapter with strict schemas, no tools and store=False.

Services validate grounding and citations; opting out of response storage is not
a blanket guarantee about provider retention.
"""
import json

from django.conf import settings
from openai import OpenAI

from ..generation_config import (GENERATION_MAX_OUTPUT_TOKENS, GENERATION_TIMEOUT_SECONDS,
                                 GENERATION_MAX_RETRIES, MAX_RESPONSE_BYTES)
from .common import GenerationError
from ..diagnostics import generation_model_metadata, stage


def _unique_object(pairs):
    """Reject duplicate JSON keys instead of allowing later keys to silently overwrite
    validated response fields.
    """
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate response key.')
        result[key] = value
    return result


class OpenAIJSONProvider:
    """Shared OpenAI Responses transport requesting strict structured JSON.
    
    No browsing/execution tools are supplied; response storage is disabled per call.
    Tier-specific prompts and semantic checks remain outside this transport adapter.
    """
    schema_name = 'generated_answer'
    tier = 'TIER_1'

    def __init__(self):
        """Validate backend key/model configuration without printing secrets or
        constructing a provider request yet.
        """
        key = getattr(settings, 'OPENAI_API_KEY', '')
        if not isinstance(key, str) or not key.strip():
            raise GenerationError('CONFIGURATION')
        from ..model_selection import generation_model
        self._api_key, self.model = key.strip(), generation_model(self.tier)

    def generate(self, prompt):
        """Request strict structured JSON with store=False, reject
        incomplete/refused/unexpected output and map SDK failures to safe errors.

        Args:
            prompt: GenerationPrompt containing instructions, serialized input and
                the tier service's strict response schema.

        Returns:
            Decoded JSON, still untrusted. The tier service validates its shape
            and tier-specific answer/citation rules before any answer is stored.

        Raises:
            GenerationError: Provider request/refusal, incomplete output, excessive
                response bytes, duplicate JSON keys or malformed JSON.

        Makes a Responses API request using configured timeout/retries and closes
        its client on exit. store=False opts out of response storage; it does not
        establish a general zero-retention guarantee.
        """
        try:
            stage('PROVIDER_REQUEST')
            generation_model_metadata(self.model, self.tier)
            with OpenAI(api_key=self._api_key, base_url='https://api.openai.com/v1',
                        timeout=GENERATION_TIMEOUT_SECONDS, max_retries=GENERATION_MAX_RETRIES) as client:
                response = client.responses.create(
                    model=self.model, instructions=prompt.instructions, input=prompt.input,
                    text={'format': {'type': 'json_schema', 'name': self.schema_name,
                                     'strict': True, 'schema': prompt.schema}},
                    max_output_tokens=GENERATION_MAX_OUTPUT_TOKENS, store=False,
                )
        except Exception:
            raise GenerationError('PROVIDER_FAILURE') from None
        try:
            stage('RESPONSE_PROVIDER_FORMAT')
            # Inspect safety signals before format/status errors: an incomplete or
            # malformed envelope must never turn an explicit refusal into fallback.
            if (getattr(getattr(response, 'incomplete_details', None), 'reason', None) == 'content_filter'
                    or getattr(getattr(response, 'error', None), 'code', None) in {'content_policy_violation', 'safety_violation'}
                    or any(getattr(part, 'type', None) == 'refusal'
                           for item in response.output if getattr(item, 'type', None) == 'message'
                           for part in getattr(item, 'content', ()))):
                raise GenerationError('PROVIDER_REFUSAL')
            message_count = 0
            for item in response.output:
                if item.type == 'message':
                    message_count += 1
                    if any(part.type == 'refusal' for part in item.content):
                        raise GenerationError('PROVIDER_REFUSAL')
                    if any(part.type != 'output_text' for part in item.content):
                        raise GenerationError('INVALID_RESPONSE')
                elif item.type != 'reasoning':
                    raise GenerationError('INVALID_RESPONSE')
            if response.status != 'completed' or message_count != 1:
                raise GenerationError('INVALID_RESPONSE')
            output = response.output_text
            if not isinstance(output, str) or len(output.encode('utf-8')) > MAX_RESPONSE_BYTES:
                raise GenerationError('INVALID_RESPONSE')
            return json.loads(output, object_pairs_hook=_unique_object)
        except GenerationError:
            raise
        except Exception:
            raise GenerationError('INVALID_RESPONSE') from None


class OpenAITier1Provider(OpenAIJSONProvider):
    """Grounded-answer schema name over the shared JSON transport.
    
    The Tier 1 service supplies course-only instructions and validates every citation.
    """
    schema_name = 'course_grounded_answer'
