"""Database-wide PostgreSQL session advisory-lock ownership across stage commits and
external requests.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
from django.db import DatabaseError, connections

from .ingestion_config import INGESTION_LOCK_KEYS

_MESSAGES = {
    'BUSY': 'Another ingestion worker already owns this database queue.',
    'LOCK_LOST': 'The ingestion worker lost its database lock. Restart the worker.',
    'DATABASE': 'The ingestion database is unavailable. Restart the worker when it is ready.',
    'POSTGRESQL': 'The ingestion worker requires PostgreSQL.',
}


class QueueError(Exception):
    """Controlled Queue Error boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    def __init__(self, code):
        """Retain a controlled failure code/field and fixed safe message; never attach raw
        sensitive exception text.
        """
        self.code = code
        super().__init__(_MESSAGES[code])


class QueueLock:
    """Exclusive database-local PostgreSQL session advisory-lock ownership.

    It survives short stage commits, checks the physical session and rejects competing
    workers; replacing a connection does not preserve ownership.
    """
    def __init__(self):
        """Track the default connection's physical session and whether this lock object has
        acquired ownership.
        """
        self.db = connections['default']
        self.session = None
        self.held = False

    def _owned(self):
        """Inspect PostgreSQL advisory-lock ownership for the current physical backend
        session and configured lock keys.
        """
        with self.db.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS(SELECT 1 FROM pg_locks WHERE locktype = 'advisory' "
                "AND pid = pg_backend_pid() AND classid = %s AND objid = %s "
                "AND objsubid = 2 AND granted)", INGESTION_LOCK_KEYS,
            )
            return cursor.fetchone()[0]

    def __enter__(self):
        """Reject nested/competing workers and acquire the database-local session advisory
        lock without blocking.
        """
        if self.db.vendor != 'postgresql':
            raise QueueError('POSTGRESQL')
        try:
            # PostgreSQL session locks are reentrant; reject a nested worker on
            # this same connection as well as a worker on a different connection.
            if self._owned():
                raise QueueError('BUSY')
            with self.db.cursor() as cursor:
                # A row lock would end at a stage commit. A session advisory lock
                # keeps one conforming worker in charge across all short commits.
                cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', INGESTION_LOCK_KEYS)
                if not cursor.fetchone()[0]:
                    raise QueueError('BUSY')
            self.session = self.db.connection
            self.held = True
            return self
        except DatabaseError:
            raise QueueError('DATABASE') from None

    def ensure_owned(self):
        """Reject a lost, closed or replaced connection before trusting worker writes, even
        if Django reconnects automatically.
        """
        if (not self.held or self.db.connection is not self.session
                or self.session is None or self.session.closed):
            raise QueueError('LOCK_LOST')
        try:
            if not self._owned():
                raise QueueError('LOCK_LOST')
        except DatabaseError:
            raise QueueError('DATABASE') from None

    def __exit__(self, *exception):
        """Release only the original owned session's advisory lock; close that session if a
        database error prevents safe unlock.
        """
        try:
            if self.held and self.db.connection is self.session and not self.session.closed:
                with self.db.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_unlock(%s, %s)', INGESTION_LOCK_KEYS)
        except DatabaseError:
            # Close the original physical session, never unlock a replacement one.
            if self.session is not None:
                self.session.close()
        finally:
            self.held = False
