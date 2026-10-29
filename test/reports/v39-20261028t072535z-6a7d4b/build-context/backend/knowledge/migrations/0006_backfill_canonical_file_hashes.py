"""Reserve one legacy file per digest, preserving every duplicate and citation.

This is deliberately separate from uniqueness. Unreadable files remain NULL;
no extraction, embeddings, deletion or provider/network operation occurs.
"""
import hashlib
import logging
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db import migrations
from django.db.models import Count


def stored_digest(source):
    """Hash a bounded, private local file; unsafe/unavailable references stay NULL."""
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
        digest = hashlib.sha256()
        with source.file.storage.open(name, 'rb') as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)
        return digest.hexdigest()
    except (OSError, ValueError, NotImplementedError):
        return None


def backfill(apps, schema_editor):
    """Choose citation-backed copies first, then INDEXED copies and oldest upload.

    Only the chosen source gains a hash. Source/chunk/vector/citation identities
    and all redundant files remain unchanged. Historical models keep this replayable.
    """
    Source = apps.get_model('knowledge', 'KnowledgeSource')
    Citation = apps.get_model('chat', 'Citation')
    alias = schema_editor.connection.alias
    references = dict(Citation.objects.using(alias).values('source_identifier_snapshot')
                      .annotate(total=Count('pk')).values_list('source_identifier_snapshot', 'total'))
    groups = {}
    unavailable = 0
    for source in Source.objects.using(alias).filter(source_type__in=['PDF', 'PPTX', 'DOCX']).order_by('uploaded_at', 'id'):
        digest = stored_digest(source)
        if digest is None:
            unavailable += 1
            continue
        groups.setdefault(digest, []).append(source)
    for digest, sources in groups.items():
        canonical = min(sources, key=lambda s: (
            -references.get(s.pk, 0), s.status != 'INDEXED', s.uploaded_at, str(s.pk)))
        Source.objects.using(alias).filter(pk=canonical.pk).update(content_hash=digest)
    if unavailable:
        logging.getLogger(__name__).warning(
            '%s legacy file sources were unavailable; their hashes remain NULL.', unavailable)


class Migration(migrations.Migration):
    dependencies = [('knowledge', '0005_knowledgesource_content_hash'), ('chat', '0002_citation_chunk')]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
