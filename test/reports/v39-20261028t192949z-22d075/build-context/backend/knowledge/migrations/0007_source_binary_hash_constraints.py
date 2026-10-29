"""Protect non-NULL file identities after the safe canonical-only backfill."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0006_backfill_canonical_file_hashes')]
    operations = [
        migrations.AddConstraint(model_name='knowledgesource', constraint=models.UniqueConstraint(
            fields=['content_hash'], condition=models.Q(
                source_type__in=['PDF', 'PPTX', 'DOCX'], content_hash__isnull=False),
            name='source_binary_hash_unique')),
        migrations.AddConstraint(model_name='knowledgesource', constraint=models.CheckConstraint(
            condition=models.Q(content_hash__isnull=True) | models.Q(
                source_type__in=['PDF', 'PPTX', 'DOCX'], content_hash__regex=r'^[0-9a-f]{64}$'),
            name='source_binary_hash_valid')),
    ]
