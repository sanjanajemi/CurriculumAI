"""Preserve the existing shared selection for both tiers before allowing independent changes."""
from django.db import migrations, models


def preserve_shared_choice(apps, schema_editor):
    configuration = apps.get_model('qa', 'GenerationConfiguration')
    configuration.objects.using(schema_editor.connection.alias).update(tier_2_model_id=models.F('model_id'))


class Migration(migrations.Migration):
    dependencies = [('qa', '0001_generation_configuration')]
    operations = [
        migrations.AddField(model_name='generationconfiguration', name='tier_2_model_id',
                            field=models.CharField(max_length=128, blank=True)),
        migrations.AddField(model_name='generationmodelchange', name='tier',
                            field=models.CharField(max_length=16, choices=[('SHARED', 'Legacy shared'), ('TIER_1', 'Tier 1'), ('TIER_2', 'Tier 2')], default='SHARED')),
        migrations.RunPython(preserve_shared_choice, migrations.RunPython.noop),
    ]
