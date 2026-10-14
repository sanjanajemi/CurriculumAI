"""Schemas for administrator knowledge lifecycle and privacy-preserving aggregate usage."""
from drf_spectacular.utils import OpenApiExample
from rest_framework import serializers
from config.schema import EmptySerializer, PAGE, operation, page_serializer
from .serializers import FileSourceSerializer, KnowledgeSourceSerializer, KnowledgeSourceUsageSerializer, WebsiteSourceSerializer
from .models import KnowledgeSource

# Export actual choices for enum naming without duplicating the model vocabulary.
SOURCE_TYPES = KnowledgeSource.SourceType.choices
SOURCE_STATUSES = KnowledgeSource.Status.choices
PROCESSING_STAGES = KnowledgeSource.Stage.choices


class DuplicateSourceResponseSerializer(serializers.Serializer):
    """Public file conflict contract; hashes and private storage paths are excluded."""
    code = serializers.ChoiceField(choices=['DUPLICATE_SOURCE'])
    detail = serializers.CharField()

SOURCE_EXAMPLE = OpenApiExample('Queued PDF source', response_only=True, status_codes=['201'], value={
    'id': '11111111-1111-4111-8111-111111111111', 'title': 'Programming lecture',
    'source_type': 'PDF', 'original_filename': 'lecture.pdf', 'source_url': '',
    'status': 'QUEUED', 'current_stage': '', 'failed_stage': '', 'error_message': '',
    'uploaded_at': '2026-01-01T12:00:00Z', 'processing_started_at': None,
    'processing_completed_at': None, 'deletion_requested_at': None, 'delete_after': None, 'undo_available': False,
})
SOURCE_SCHEMAS = {
    'UploadSourceView': {'post': operation('Knowledge sources', 'Upload one course document', 'administrator',
        request={'multipart/form-data': FileSourceSerializer}, response=KnowledgeSourceSerializer, status=201, write=True,
        errors=(400, 403, 409, 413, 415, 503), examples=(SOURCE_EXAMPLE, OpenApiExample(
            'Duplicate binary file', response_only=True, status_codes=['409'], value={
                'code': 'DUPLICATE_SOURCE', 'detail': 'This file has already been uploaded.'})),
        responses={409: DuplicateSourceResponseSerializer},
        description='Use the binary file picker with one real .pdf, .pptx or .docx (maximum 200 MB = 209715200 bytes, inclusive) and an optional title. Extension, signature/package and filename are validated. Independent expanded-package/parser safety limits still apply. SHA-256 identifies file bytes independently of names. An existing binary returns 409 DUPLICATE_SOURCE before storage/ingestion. Returns QUEUED for a new file; a backend worker performs extraction and indexing later. Files are private, not public media URLs.')},
    'WebsiteSourceView': {'post': operation('Knowledge sources', 'Register a website for later ingestion', 'administrator',
        request=WebsiteSourceSerializer, response=KnowledgeSourceSerializer, status=201, write=True,
        errors=(400, 403, 415, 503), examples=(OpenApiExample('Public website', request_only=True,
            value={'title': 'Programming reference', 'source_url': 'https://example.com/programming'}),),
        description='Accepts only structurally valid public HTTP/HTTPS URLs. Does not fetch during this request. Extraction later checks DNS, destination IPs, redirects, limits and TLS to prevent SSRF.' )},
    'SourceListView': {'get': operation('Knowledge sources', 'List sources with aggregate usage counts', 'administrator',
        operation_id='knowledge_sources_list',
        response=page_serializer('KnowledgeSourcePage', KnowledgeSourceUsageSerializer), parameters=(PAGE,), errors=(403, 404, 503),
        description='distinct_user_count and conversation_count count distinct registered users/conversations with Tier 1 assistant citations. Duplicate citations, Tier 2 and student messages do not inflate counts. No identities, conversation IDs, activity times or content are returned.')},
    'SourceDetailView': {'get': operation('Knowledge sources', 'Read safe source details and aggregate usage', 'administrator',
        response=KnowledgeSourceUsageSerializer, errors=(403, 404, 503),
        description='Includes processing stage/error and aggregate counts, excluding vectors, file storage paths, student identifiers and conversation data.')},
    'RetrySourceView': {'post': operation('Knowledge sources', 'Requeue a failed source', 'administrator',
        request=EmptySerializer, response=KnowledgeSourceSerializer, status=202, write=True, errors=(400, 403, 404, 409, 415, 503),
        description='Send {}. Only FAILED sources may be retried. Persistent sequential ingestion resumes independently of the browser; conflicting source states return 409.')},
    'DeleteSourceView': {'post': operation('Knowledge sources', 'Request source deletion with a two-minute undo window', 'administrator',
        request=EmptySerializer, response=KnowledgeSourceSerializer, status=202, write=True, errors=(400, 403, 404, 409, 415, 503),
        description='Send {}. Sets PENDING_DELETION and immediately excludes the source from new retrieval. After the deadline the deletion worker removes the source, file, chunks and vectors. Historical messages and citation snapshots remain; live citation links become null.')},
    'UndoDeleteSourceView': {'post': operation('Knowledge sources', 'Undo pending deletion before its deadline', 'administrator',
        request=EmptySerializer, response=KnowledgeSourceSerializer, write=True, errors=(400, 403, 404, 409, 415, 503),
        description='Send {}. Requires PENDING_DELETION and an unexpired two-minute window. Restores the prior usable state without unnecessary re-ingestion. Expired requests return 409 even if cleanup has not run yet.')},
}
