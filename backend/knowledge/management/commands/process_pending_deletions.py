"""Independent expired-deletion cleanup command with bounded sweeps and optional continuous
polling.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
import math
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection

from ...deletion import DELETION_POLL_SECONDS, process_due_deletions


class Command(BaseCommand):
    """Django CLI adapter for process pending deletions.
    
    Runs outside HTTP requests; service functions own state transitions and safety
    checks.
    """
    help = 'Delete expired pending sources once, or poll continuously with --watch.'

    def add_arguments(self, parser):
        """Expose one-sweep/watch cleanup modes and the bounded polling interval."""
        parser.add_argument('--watch', action='store_true')
        parser.add_argument('--poll-seconds', type=float, default=DELETION_POLL_SECONDS,
                            help='Polling interval with --watch, between 0.1 and 60 seconds.')

    def handle(self, *args, **options):
        """Run durable expired-source sweeps outside caller transactions and handle
        polling, partial failure and Ctrl+C safely.
        """
        if connection.in_atomic_block:
            raise CommandError('Run the deletion command outside a database transaction.')
        interval = options['poll_seconds']
        if (type(interval) not in (int, float) or not math.isfinite(interval)
                or not 0.1 <= interval <= 60):
            raise CommandError('Polling interval must be between 0.1 and 60 seconds.')
        try:
            while True:
                result = process_due_deletions()
                if result.deleted or result.failed or not options['watch']:
                    self.stdout.write(f'Source cleanup: {result.deleted} deleted, '
                                      f'{result.failed} failed, {result.skipped} skipped.')
                if not options['watch']:
                    if result.failed:
                        raise CommandError('Some source deletions failed. Pending sources remain for retry.')
                    return
                time.sleep(interval)
        except DatabaseError:
            raise CommandError('Source deletion database is unavailable. Restart cleanup when it is ready.') from None
        except KeyboardInterrupt:
            self.stdout.write('Source cleanup stopped. Pending deletions remain for the next run.')
