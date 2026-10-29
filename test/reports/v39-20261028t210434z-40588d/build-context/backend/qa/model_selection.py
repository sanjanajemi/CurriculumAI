"""Approved generation IDs, transactional administrator changes and request-local snapshots.

Each tier has an independent override, defaulting to OPENAI_CHAT_MODEL.
No process cache is used: each QA request reads PostgreSQL once, then retains that
selection through fallback and quotation regeneration. Embeddings are independent.
"""
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from .generation.common import GenerationError
from .models import GenerationConfiguration, GenerationModelChange

# Reviewed against official model pages on 2026-10-21. These IDs support Responses,
# instructions, strict text.format JSON Schema, max_output_tokens and store=False.
# No temperature, tools or model-specific reasoning settings are added by this feature.
APPROVED_MODELS = (
    {'id': 'gpt-5.4-nano', 'display_name': 'GPT-5.4 nano — Economy', 'tier_1': True, 'tier_2': True},
    {'id': 'gpt-5.4-mini', 'display_name': 'GPT-5.4 mini — Cost-conscious', 'tier_1': True, 'tier_2': True},
    {'id': 'gpt-6-luna', 'display_name': 'GPT-6 Luna', 'tier_1': True, 'tier_2': True},
    {'id': 'gpt-6-sol', 'display_name': 'GPT-6 Sol', 'tier_1': True, 'tier_2': True},
    {'id': 'gpt-6-astra', 'display_name': 'GPT-6 Astra', 'tier_1': True, 'tier_2': True},
    {'id': 'gpt-6.1-sol', 'display_name': 'GPT-6.1 Sol — Higher-capability', 'tier_1': True, 'tier_2': True},
)
APPROVED_IDS = frozenset(option['id'] for option in APPROVED_MODELS)
# Shared OpenAPI enum name for the identical choice sets in both tier inputs.
APPROVED_CHOICES = tuple(sorted(APPROVED_IDS))
_request_selection = ContextVar('qa_generation_model_selection', default=None)


@dataclass(frozen=True)
class ModelSelection:
    """Immutable model/source snapshot, containing no provider credentials."""
    model_id: str | None
    source: str
    updated_at: datetime | None = None
    tier_2_model_id: str | None = None
    tier_2_source: str = 'environment'


def read_selection():
    """Read the override without creating a row; absent/blank overrides retain .env defaults."""
    row = GenerationConfiguration.objects.filter(pk=1).first()
    value = getattr(settings, 'OPENAI_CHAT_MODEL', '')
    default = value.strip() if isinstance(value, str) else None
    return ModelSelection(
        row.model_id if row and row.model_id else default,
        'database' if row and row.model_id else 'environment',
        row.updated_at if row else None,
        row.tier_2_model_id if row and row.tier_2_model_id else default,
        'database' if row and row.tier_2_model_id else 'environment')


def begin_generation_request():
    """Freeze one database read before retrieval. Provider injection still works without API keys."""
    return _request_selection.set(read_selection())


def end_generation_request(token):
    """Always release the ContextVar token so another request cannot inherit this selection."""
    if token is not None:
        _request_selection.reset(token)


def generation_model(tier='TIER_1'):
    """Resolve the request snapshot (or a direct service call) and fail closed on unknown IDs."""
    selection = _request_selection.get() or read_selection()
    if tier not in ('TIER_1', 'TIER_2'):
        raise GenerationError('CONFIGURATION')
    model_id = selection.model_id if tier == 'TIER_1' else selection.tier_2_model_id
    if model_id not in APPROVED_IDS:
        raise GenerationError('CONFIGURATION')
    return model_id


def configuration_response():
    """Expose approved non-secret model information, never arbitrary environment values."""
    selection = read_selection()
    valid = selection.model_id in APPROVED_IDS
    tier_2_valid = selection.tier_2_model_id in APPROVED_IDS
    return {'tier_1_model_id': selection.model_id if valid else None,
            'tier_2_model_id': selection.tier_2_model_id if tier_2_valid else None,
            'configured': valid and tier_2_valid, 'tier_2_source': selection.tier_2_source,
            'source': selection.source, 'updated_at': selection.updated_at,
            'options': [dict(option) for option in APPROVED_MODELS]}


def change_generation_model(user, model_id, tier_2_model_id):
    """Lock account then singleton, atomically commit override and attribution audit.

    Account permissions are rechecked under lock. Concurrent first saves converge
    on pk=1 via get_or_create; later saves serialize on that row. No-op saves do not
    create duplicate audit entries. No OpenAI request is made.
    """
    if model_id not in APPROVED_IDS or tier_2_model_id not in APPROVED_IDS:
        raise GenerationError('CONFIGURATION')
    with transaction.atomic():
        administrator = get_user_model().objects.select_for_update().filter(
            pk=user.pk, is_active=True, is_staff=True).first()
        if administrator is None:
            raise PermissionDenied
        GenerationConfiguration.objects.get_or_create(pk=1)
        row = GenerationConfiguration.objects.select_for_update().get(pk=1)
        previous = read_selection()
        changed = []
        # Both selections commit together; a failed audit cannot leave half a change.
        for tier, field, selected, old in (
                ('TIER_1', 'model_id', model_id, previous.model_id),
                ('TIER_2', 'tier_2_model_id', tier_2_model_id, previous.tier_2_model_id)):
            if getattr(row, field) != selected:
                GenerationModelChange.objects.create(
                    tier=tier, previous_model=old if old in APPROVED_IDS else '', new_model=selected,
                    administrator=administrator, administrator_identifier=str(administrator.pk))
                setattr(row, field, selected)
                changed.append(field)
        if changed:
            row.save(update_fields=[*changed, 'updated_at'])
        return configuration_response()
