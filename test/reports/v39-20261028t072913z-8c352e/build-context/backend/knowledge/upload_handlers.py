"""Reject multi-file requests and excessive actual received bytes before downstream storage
proceeds.

Belongs to knowledge.
"""

from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler, StopUpload


class SingleSourceUploadHandler(FileUploadHandler):
    """Limit multipart file count and actual bytes before downstream upload storage.

    Install before CSRF can parse the body. This guard does not authorise callers;
    AdministratorSourceView checks the role before session authentication parses it."""

    def __init__(self, request):
        """Initialize counters for the number of uploaded files and actual bytes received
        for the current file.
        """
        super().__init__(request)
        self.files_seen = 0
        self.bytes_seen = 0

    def new_file(self, field_name, *args, **kwargs):
        """Accept exactly one multipart file named file; stop additional or misnamed files
        before downstream storage.
        """
        self.files_seen += 1
        self.bytes_seen = 0
        if field_name != 'file' or self.files_seen != 1:
            self.request.knowledge_upload_error = 'one_file'
            raise StopUpload(connection_reset=False)
        super().new_file(field_name, *args, **kwargs)

    def receive_data_chunk(self, raw_data, start):
        """Count actual bytes and stop once the source size cap is exceeded; otherwise pass
        bytes to Django's storage handlers.
        """
        self.bytes_seen += len(raw_data)
        if self.bytes_seen > settings.KNOWLEDGE_MAX_FILE_BYTES:
            self.request.knowledge_upload_error = 'too_large'
            raise StopUpload(connection_reset=False)
        return raw_data

    def file_complete(self, file_size):
        """Leave completed-file construction to Django's downstream upload handlers by
        returning None.
        """
        return None
