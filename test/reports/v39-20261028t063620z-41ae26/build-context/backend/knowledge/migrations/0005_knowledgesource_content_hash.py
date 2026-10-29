"""Add nullable identity without removing or invalidating existing duplicate rows."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0004_ingestion_queue')]
    operations = [migrations.AddField(
        model_name='knowledgesource', name='content_hash',
        field=models.CharField(max_length=64, null=True, blank=True, editable=False),
    )]
