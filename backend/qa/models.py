"""Generation configuration and content-free change audit; answers remain owned by chat."""

from django.conf import settings
from django.db import models


class GenerationConfiguration(models.Model):
    """Independent tier overrides; blank fields use the environment default.

    model_id retains its original database name and now controls Tier 1 only.
    """
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    model_id = models.CharField(max_length=128, blank=True)
    tier_2_model_id = models.CharField(max_length=128, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='generation_config_singleton')]


class GenerationModelChange(models.Model):
    """Append-only service audit with no credentials, questions or generated content."""
    previous_model = models.CharField(max_length=128, blank=True)
    tier = models.CharField(max_length=16, choices=[('SHARED', 'Legacy shared'), ('TIER_1', 'Tier 1'), ('TIER_2', 'Tier 2')], default='SHARED')
    new_model = models.CharField(max_length=128)
    administrator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    # Preserve attribution if account deletion later removes the optional FK.
    administrator_identifier = models.CharField(max_length=128)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at', '-pk']
