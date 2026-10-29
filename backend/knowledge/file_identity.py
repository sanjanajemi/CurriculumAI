"""Trusted binary identity for uploads and transitional, unhashed legacy files.

SHA-256 identifies file bytes, independently of names or extracted text. Reading
never invokes extraction or providers; streams are rewound for subsequent storage.
"""
import hashlib
from pathlib import Path, PurePosixPath

from django.conf import settings

BINARY_TYPES = ('PDF', 'PPTX', 'DOCX')
HASH_CONSTRAINT = 'source_binary_hash_unique'
HASH_READ_BYTES = 1024 * 1024


def stream_sha256(stream):
    """Return a hexadecimal SHA-256 digest of all bytes from a seekable binary stream.

    Reads in bounded blocks and leaves the cursor at zero, not its original offset,
    so subsequent storage sees the whole file. Read/seek errors propagate to the
    caller's failure boundary. This neither extracts content nor writes to storage.
    """
    digest = hashlib.sha256()
    try:
        stream.seek(0)
        while block := stream.read(HASH_READ_BYTES):
            digest.update(block)
        return digest.hexdigest()
    finally:
        stream.seek(0)


def legacy_file_hash(source):
    """Read only a safe existing private local file; unavailable files return None.

    Legacy duplicates intentionally retain NULL hashes. This read-only fallback
    keeps their bytes reserved even if their hashed canonical copy is later deleted.
    """
    name = source.file.name
    logical = PurePosixPath(name)
    if (not name or '\\' in name or logical.is_absolute() or '..' in logical.parts
            or len(logical.parts) < 2 or logical.parts[0] != 'knowledge_sources'):
        return None
    try:
        path = Path(source.file.storage.path(name)).resolve()
        root = (Path(settings.MEDIA_ROOT) / 'knowledge_sources').resolve()
        if not path.is_relative_to(root) or path == root:
            return None
        with source.file.storage.open(name, 'rb') as stream:
            return stream_sha256(stream)
    except (OSError, ValueError, NotImplementedError):
        return None


def binary_already_registered(digest, queryset):
    """Check every surviving file status; never release a pending-deletion hash."""
    files = queryset.filter(source_type__in=BINARY_TYPES)
    if files.filter(content_hash=digest).exists():
        return True
    return any(legacy_file_hash(source) == digest
               for source in files.filter(content_hash__isnull=True).iterator())
