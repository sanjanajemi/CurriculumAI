"""Allow explicit technical-recovery reasons without rewriting historical messages."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('chat', '0004_conversation_archived_at')]
    operations = [
        migrations.AlterField(
            model_name='message', name='fallback_reason',
            field=models.CharField(blank=True, max_length=32, choices=[
                ('INSUFFICIENT_EVIDENCE', 'Insufficient evidence'),
                ('RETRIEVAL_FAILURE', 'Retrieval unavailable'),
                ('EMPTY_CORPUS', 'No indexed course material'),
                ('CITATION_VALIDATION_FAILURE', 'Course citations could not be validated'),
                ('RESPONSE_VALIDATION_FAILURE', 'Course response could not be validated'),
                ('SOURCE_VERIFICATION_FAILURE', 'Course evidence changed or became unavailable'),
            ])),
        migrations.RemoveConstraint(model_name='message', name='message_response_metadata_valid'),
        migrations.AddConstraint(
            model_name='message',
            constraint=models.CheckConstraint(
                condition=models.Q(role='STUDENT', tier='', fallback_reason='')
                | models.Q(role='ASSISTANT', tier='TIER_1', fallback_reason='')
                | models.Q(role='ASSISTANT', tier='TIER_2', fallback_reason__in=[
                    'INSUFFICIENT_EVIDENCE', 'RETRIEVAL_FAILURE', 'EMPTY_CORPUS',
                    'CITATION_VALIDATION_FAILURE', 'RESPONSE_VALIDATION_FAILURE', 'SOURCE_VERIFICATION_FAILURE']),
                name='message_response_metadata_valid')),
    ]
