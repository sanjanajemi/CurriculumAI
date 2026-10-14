"""Active-administrator source endpoints with private storage references excluded from
responses.

Belongs to knowledge.
"""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema_view
from .api_schema import SOURCE_SCHEMAS
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdministrator
from . import services
from . import deletion
from .models import KnowledgeSource
from .serializers import (FileSourceSerializer, KnowledgeSourceSerializer,
                          KnowledgeSourceUsageSerializer, WebsiteSourceSerializer)
from .usage import sources_with_usage
from .upload_handlers import SingleSourceUploadHandler
from .validation import InvalidSourceInput

logger = logging.getLogger(__name__)


class SourceUnavailable(APIException):
    """Controlled Source Unavailable boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Knowledge source storage is temporarily unavailable. Please try again later.'
    default_code = 'source_unavailable'


class UploadTooLarge(APIException):
    """Controlled Upload Too Large boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = 'Maximum uploaded file size is 200 MB per file.'
    default_code = 'upload_too_large'


class SourceRetryConflict(APIException):
    """Controlled Source Retry Conflict boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'Only a failed knowledge source can be retried.'
    default_code = 'source_retry_conflict'


class SourceDeletionConflict(APIException):
    """Controlled Source Deletion Conflict boundary failure.

    Callers map this condition to a safe response instead of exposing raw internal
    errors.
    """
    status_code = status.HTTP_409_CONFLICT
    default_detail = 'The source deletion operation is not available.'
    default_code = 'source_deletion_conflict'


@method_decorator(never_cache, name='dispatch')
class AdministratorSourceView(APIView):
    """Active-staff source API base with early role checks and fixed safe failures."""
    permission_classes = [IsAdministrator]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def initial(self, request, *args, **kwargs):
        # Session-only authentication uses this same Django user. Reject roles before
        # SessionAuthentication's CSRF check can parse/store multipart temporary files.
        """Deny non-administrators before session CSRF processing can parse/store multipart
        files, then run normal DRF initialization.
        """
        if not IsAdministrator().has_permission(request._request, self):
            raise PermissionDenied()
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        """Translate domain errors to safe HTTP failures without returning raw
        database/provider paths or exception text.
        """
        if isinstance(exc, services.DuplicateSource):
            return Response({'code': 'DUPLICATE_SOURCE',
                             'detail': 'This file has already been uploaded.'}, status=409)
        if isinstance(exc, services.SourceAccessDenied):
            exc = PermissionDenied()
        elif isinstance(exc, services.SourceRetryConflict):
            exc = SourceRetryConflict()
        elif isinstance(exc, deletion.DeletionConflict):
            exc = SourceDeletionConflict(str(exc))
        elif isinstance(exc, KnowledgeSource.DoesNotExist):
            exc = Http404()
        elif isinstance(exc, InvalidSourceInput):
            exc = ValidationError(exc.errors)
        elif not isinstance(exc, (APIException, Http404, DjangoPermissionDenied)):
            logger.warning('Knowledge source operation failed.')
            exc = SourceUnavailable()
        return super().handle_exception(exc)


@extend_schema_view(**SOURCE_SCHEMAS['UploadSourceView'])
class UploadSourceView(AdministratorSourceView):
    """HTTP adapter for Upload Source.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    parser_classes = [MultiPartParser]

    def initialize_request(self, request, *args, **kwargs):
        # Must precede SessionAuthentication's CSRF check, which can read request.POST.
        """Install the byte/file-count upload guard before authentication or CSRF can read
        multipart request data.
        """
        request.upload_handlers.insert(0, SingleSourceUploadHandler(request))
        return super().initialize_request(request, *args, **kwargs)

    def post(self, request):
        """Validate one upload, surface safe size/type errors and return a queued source
        without processing it inline.
        """
        data = request.data
        upload_error = getattr(request._request, 'knowledge_upload_error', None)
        if upload_error == 'too_large':
            raise UploadTooLarge
        if upload_error:
            raise ValidationError({'file': 'Send exactly one file using the file field.'})
        serializer = FileSourceSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        source = services.register_file(request.user, values['file'], title=values.get('title'))
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_201_CREATED)


@extend_schema_view(**SOURCE_SCHEMAS['WebsiteSourceView'])
class WebsiteSourceView(AdministratorSourceView):
    """HTTP adapter for Website Source.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def post(self, request):
        """Validate and register one queued public website without fetching it in the HTTP
        request.
        """
        serializer = WebsiteSourceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source = services.register_website(request.user, **serializer.validated_data)
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_201_CREATED)


class SourcePagination(PageNumberPagination):
    """Bound list-response size using the shared fifty-record page limit."""
    page_size = 50


@extend_schema_view(**SOURCE_SCHEMAS['SourceListView'])
class SourceListView(AdministratorSourceView):
    """HTTP adapter for Source List.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def get(self, request):
        """Paginate safe source details with SQL-annotated distinct usage counts under
        administrator permission.
        """
        paginator = SourcePagination()
        page = paginator.paginate_queryset(sources_with_usage(), request)
        return paginator.get_paginated_response(KnowledgeSourceUsageSerializer(page, many=True).data)


@extend_schema_view(**SOURCE_SCHEMAS['SourceDetailView'])
class SourceDetailView(AdministratorSourceView):
    """HTTP adapter for Source Detail.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def get(self, request, source_id):
        """Return one existing source's safe details and aggregate counts; no private
        storage path or chat data is serialized.
        """
        source = get_object_or_404(sources_with_usage(), pk=source_id)
        return Response(KnowledgeSourceUsageSerializer(source).data)


@extend_schema_view(**SOURCE_SCHEMAS['RetrySourceView'])
class RetrySourceView(AdministratorSourceView):
    """HTTP adapter for Retry Source.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def post(self, request, source_id):
        """Accept an empty request and requeue only a FAILED source for a complete worker
        restart.
        """
        if request.data:
            raise ValidationError({'non_field_errors': ['Retry accepts an empty request only.']})
        source = services.retry_source(request.user, source_id)
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_202_ACCEPTED)


@extend_schema_view(**SOURCE_SCHEMAS['DeleteSourceView'])
class DeleteSourceView(AdministratorSourceView):
    """HTTP adapter for Delete Source.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def post(self, request, source_id):
        """Accept an empty request and schedule administrator deletion with the
        backend-owned two-minute undo window.
        """
        if not isinstance(request.data, dict) or request.data:
            raise ValidationError({'non_field_errors': ['Delete accepts an empty request only.']})
        source = deletion.request_deletion(request.user, source_id)
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_202_ACCEPTED)


@extend_schema_view(**SOURCE_SCHEMAS['UndoDeleteSourceView'])
class UndoDeleteSourceView(AdministratorSourceView):
    """HTTP adapter for Undo Delete Source.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def post(self, request, source_id):
        """Accept an empty request and delegate deadline-checked deletion cancellation;
        expired undo returns a conflict.
        """
        if not isinstance(request.data, dict) or request.data:
            raise ValidationError({'non_field_errors': ['Undo deletion accepts an empty request only.']})
        source = deletion.undo_deletion(request.user, source_id)
        return Response(KnowledgeSourceSerializer(source).data)
