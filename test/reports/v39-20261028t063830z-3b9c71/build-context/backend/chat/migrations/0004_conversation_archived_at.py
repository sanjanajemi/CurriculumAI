"""Add optional archival state; existing conversation rows remain active (NULL)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('chat', '0003_conversation_manual_title')]

    operations = [
        migrations.AddField(
            model_name='conversation', name='archived_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
