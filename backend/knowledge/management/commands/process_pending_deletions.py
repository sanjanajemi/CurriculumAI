"""Independent expired-deletion cleanup command with bounded sweeps and optional continuous
polling.

Belongs to knowledge.
"""
import math
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection
from accounts.student_account import process_pending_account_deletions

from ...deletion import DELETION_POLL_SECONDS, process_due_deletions


class Command(BaseCommand):
    """Clean expired source and student-account deletions independently of browsers.

    Runs once or watches continuously. Source cleanup and account cleanup retain
    their own transaction/undo rules; this command reports counts and safe errors
    without reading conversation content. Production must supervise the process.
    """
    help = 'Delete expired pending sources/accounts once, or poll continuously with --watch.'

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
                # Account deadlines are backend-owned too: closing a browser must
                # neither cancel deletion nor be necessary to finish it.
                accounts_deleted, accounts_failed = process_pending_account_deletions()
                if accounts_deleted or accounts_failed or not options['watch']:
                    self.stdout.write(f'Account cleanup: {accounts_deleted} deleted, {accounts_failed} failed.')
                if result.deleted or result.failed or not options['watch']:
                    self.stdout.write(f'Source cleanup: {result.deleted} deleted, '
                                      f'{result.failed} failed, {result.skipped} skipped.')
                if not options['watch']:
                    if result.failed or accounts_failed:
                        raise CommandError('Some deletions failed. Pending records remain for retry.')
                    return
                time.sleep(interval)
        except DatabaseError:
            raise CommandError('Source deletion database is unavailable. Restart cleanup when it is ready.') from None
        except KeyboardInterrupt:
            self.stdout.write('Source cleanup stopped. Pending deletions remain for the next run.')
