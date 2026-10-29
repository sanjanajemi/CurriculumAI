"""Browser-independent ingestion worker command with drain/watch modes and safe progress
output.

Belongs to knowledge.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from ...ingestion import IngestionWorker
from ...ingestion_config import INGESTION_POLL_SECONDS
from ...ingestion_lock import QueueError


class Command(BaseCommand):
    """Drain or watch the persistent source queue outside the upload HTTP request.

    IngestionWorker owns the singleton lock and stage transitions; the command
    validates invocation and prints safe progress/counts. It may make paid embedding
    calls for queued sources. Production must supervise watch-mode execution.
    """
    help = 'Drain queued knowledge sources sequentially, or poll continuously with --watch.'

    def add_arguments(self, parser):
        """Expose explicit watch and bounded polling options for the standalone ingestion
        process.
        """
        parser.add_argument('--watch', action='store_true', help='Wait for future uploads until stopped.')
        parser.add_argument('--poll-seconds', type=float, default=INGESTION_POLL_SECONDS,
                            help='Polling interval with --watch, between 0.1 and 60 seconds.')

    def handle(self, *args, **options):
        """Refuse outer transactions, run the sequential worker and print safe stage/count
        summaries or restart instructions.
        """
        if connection.in_atomic_block:
            raise CommandError('Run the ingestion command outside a database transaction.')

        def progress(source_id, stage, status):
            """Print only source ID, status and stage; never source text, student history
            or provider secrets.
            """
            self.stdout.write(f'{source_id} {status} {stage}')

        try:
            result = IngestionWorker(on_progress=progress).run(
                watch=options['watch'], poll_seconds=options['poll_seconds'])
        except QueueError as error:
            raise CommandError(str(error)) from None
        except ValueError:
            raise CommandError('Polling interval must be between 0.1 and 60 seconds.') from None
        except KeyboardInterrupt:
            self.stdout.write('Ingestion worker stopped. Restart it to continue queued sources.')
            return
        self.stdout.write(f'Queue drained: {result.indexed} indexed, {result.failed} failed, '
                          f'{result.interrupted} interrupted sources recovered, {result.cancelled} cancelled.')
