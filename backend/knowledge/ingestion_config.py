"""Stable advisory-lock identifiers and the management worker polling interval.

Belongs to knowledge; see docs/VIVA_GUIDE.md for the end-to-end design.
"""
# Two positive int32 keys in PostgreSQL's database-local advisory-lock namespace.
INGESTION_LOCK_KEYS = (1129665109, 11)
INGESTION_POLL_SECONDS = 2.0
