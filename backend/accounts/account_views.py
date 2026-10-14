"""HTTP adapters for password recovery, student deletion and safe administrator account
information.

Belongs to accounts.
"""

from django.contrib.auth import logout, update_session_auth_hash
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from .api_schema import ACCOUNT_SCHEMAS
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, Throttled, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from . import account_management, recovery, registration, student_account
from . import email_change
from .permissions import IsAdministrator, IsStudent
from .selectors import students_with_activity_status
from .serializers import (
    AdminPasswordSerializer, AdminProfileSerializer, AdminProfileUpdateSerializer,
    DeleteAccountSerializer, RegistrationEmailSerializer, ResetLinkSerializer,
    ResetPasswordSerializer, StudentStatusSerializer,
    StudentAccountSerializer, StudentEmailUpdateSerializer, StudentPasswordChangeSerializer,
)
from .throttles import AccountMutationThrottle, PasswordChangeCodeThrottle, PasswordResetConfirmThrottle, PasswordResetRequestThrottle
from .views import AuthenticationView, PublicCsrfView


@extend_schema_view(**ACCOUNT_SCHEMAS['PasswordResetRequestView'])
class PasswordResetRequestView(PublicCsrfView):
    """HTTP adapter for Password Reset Request.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    throttle_classes = [PasswordResetRequestThrottle]

    def post(self, request):
        """Validate email and issue a generic reset receipt without revealing whether an
        eligible account exists.
        """
        serializer = RegistrationEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recovery.request_password_reset(serializer.validated_data['email'])
        return Response(
            {'detail': 'If the account is eligible, a password reset link will be emailed.'},
            status=status.HTTP_202_ACCEPTED,
        )


@method_decorator(sensitive_post_parameters('password', 'password_confirm', 'token'), name='dispatch')
class PasswordResetView(PublicCsrfView):
    """Shared CSRF, throttle and privacy boundary for body-only reset credentials."""
    throttle_classes = [PasswordResetConfirmThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        """Add no-referrer protection so a reset-link token is not forwarded as a
        navigation referrer.
        """
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Referrer-Policy'] = 'no-referrer'
        return response


@extend_schema_view(**ACCOUNT_SCHEMAS['PasswordResetValidateView'])
class PasswordResetValidateView(PasswordResetView):
    """Check a reset proof without placing its secret in an access-loggable URL."""

    def post(self, request):
        """Validate body credentials without changing the account or consuming its token."""
        serializer = ResetLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            recovery.check_reset_link(**serializer.validated_data)
        except recovery.InvalidResetLink:
            raise ValidationError({'detail': 'Invalid or expired password reset link.'}) from None
        return Response({'detail': 'Reset link is valid. Submit and confirm a new password.'})


@extend_schema_view(**ACCOUNT_SCHEMAS['PasswordResetConfirmView'])
class PasswordResetConfirmView(PasswordResetView):
    """Complete Django password recovery using credentials and passwords in the body."""

    def post(self, request):
        """Validate and save a new hashed password, report safe form errors, then clear
        this browser's login session.
        """
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            recovery.reset_password(**serializer.validated_data)
        except recovery.InvalidResetLink:
            raise ValidationError({'detail': 'Invalid or expired password reset link.'}) from None
        except recovery.PasswordFormInvalid as exc:
            raise ValidationError(exc.errors) from None
        logout(request._request)
        return Response({'detail': 'Password reset. Log in with your new password.'})


class StudentAccountBoundary(AuthenticationView):
    """Owner-only account boundary with controlled service errors and session CSRF."""
    permission_classes = [IsStudent]
    throttle_classes = [AccountMutationThrottle]
    current_password_error = 'Current password is incorrect.'

    def handle_exception(self, exc):
        """Translate known account failures; inherited handling hides unexpected errors."""
        if isinstance(exc, account_management.CurrentPasswordInvalid):
            exc = ValidationError({'current_password': self.current_password_error})
        elif isinstance(exc, account_management.EmailUnavailable):
            exc = ValidationError({'email': 'This email address is unavailable.'})
        elif isinstance(exc, account_management.EmailVerificationRequired):
            exc = ValidationError({'email': 'Use Change email address to verify your new email first.'})
        elif isinstance(exc, email_change.SameEmail):
            exc = ValidationError({'email': 'Choose a different email address from your current email.'})
        elif isinstance(exc, email_change.PasswordProofRequired):
            exc = APIException('Confirm your current password again to continue.', code='password_confirmation_required')
            exc.status_code = 409
        elif isinstance(exc, account_management.AccountAccessDenied):
            exc = PermissionDenied()
        elif isinstance(exc, registration.InvalidVerification):
            exc = ValidationError({'code': 'Code is invalid, expired or has reached the attempt limit. Request a new code.'})
        elif isinstance(exc, recovery.PasswordFormInvalid):
            exc = ValidationError(exc.errors)
        elif isinstance(exc, registration.ResendTooSoon):
            exc = Throttled(wait=exc.wait)
        elif isinstance(exc, registration.EmailDeliveryUnavailable):
            exc = APIException('Verification email could not be sent. Please try again shortly.')
            exc.status_code = 503
        elif isinstance(exc, (student_account.UndoUnavailable, student_account.AccountDeletionPending)):
            detail = ('The undo window is closed or no deletion is pending.'
                      if isinstance(exc, student_account.UndoUnavailable)
                      else 'Undo the pending deletion before changing account settings.')
            exc = APIException(detail)
            exc.status_code = 409
        return super().handle_exception(exc)


@method_decorator(sensitive_post_parameters('current_password'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['DeleteAccountView'])
class DeleteAccountView(StudentAccountBoundary):
    """Read the owner profile, reject legacy email updates or schedule reversible deletion."""

    def get(self, request):
        """Return safe owner settings; server time prevents trusting a browser clock."""
        return Response(StudentAccountSerializer(student_account.account_details(request.user)).data)

    def patch(self, request):
        """Reject the legacy password-only email path; both proofs are now required."""
        serializer = StudentEmailUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = student_account.change_email(request.user.pk, **serializer.validated_data)
        return Response(StudentAccountSerializer(student_account.account_details(user)).data)

    def delete(self, request):
        """Require explicit confirmation and current-password proof for the authenticated
        student's own account deletion.
        """
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = account_management.delete_student_account(request.user.pk, serializer.validated_data['current_password'])
        # Keep this session during the grace period so the owner can undo.
        return Response(StudentAccountSerializer(student_account.account_details(user)).data,
                        status=status.HTTP_202_ACCEPTED)


@extend_schema_view(**ACCOUNT_SCHEMAS['UndoAccountDeletionView'])
class UndoAccountDeletionView(StudentAccountBoundary):
    """Cancel only the current owner's unexpired account deletion."""

    def post(self, request):
        """The locked service, rather than client timing, decides whether undo is valid."""
        user = student_account.undo_deletion(request.user.pk)
        return Response(StudentAccountSerializer(student_account.account_details(user)).data)


@extend_schema_view(**ACCOUNT_SCHEMAS['StudentPasswordCodeView'])
class StudentPasswordCodeView(StudentAccountBoundary):
    """Retired password-code route: retain a safe response for older client versions."""
    throttle_classes = [AccountMutationThrottle, PasswordChangeCodeThrottle]

    def post(self, request):
        """Never send a code; authenticated changes now require the current password."""
        return Response({'detail': 'Use Change password with your current password. Email verification is not required.'}, status=410)


@method_decorator(sensitive_post_parameters('current_password', 'password', 'password_confirm', 'code'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['StudentPasswordView'])
class StudentPasswordView(StudentAccountBoundary):
    """Require current-password proof and Django validators for the session owner."""

    def post(self, request):
        """Save a hash, invalidate email proof and rotate this browser's session safely."""
        serializer = StudentPasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = student_account.change_password(request.user.pk, **serializer.validated_data)
        update_session_auth_hash(request._request, user)
        request.session.pop(student_account.EMAIL_CHANGE_SESSION_KEY, None)
        return Response({'detail': 'Password changed. Other sessions will be signed out.',
                         'account': StudentAccountSerializer(student_account.account_details(user)).data})


@method_decorator(sensitive_post_parameters('current_password'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['AdminProfileView'])
class AdminProfileView(AuthenticationView):
    """HTTP adapter for Admin Profile.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    permission_classes = [IsAdministrator]
    throttle_classes = [AccountMutationThrottle]

    def get(self, request):
        """Return this administrator's allowed profile fields only."""
        return Response(AdminProfileSerializer(request.user).data)

    def patch(self, request):
        """Validate a partial profile update and translate role/password/uniqueness
        failures into safe API errors.
        """
        serializer = AdminProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = account_management.update_admin_profile(request.user.pk, serializer.validated_data)
        except account_management.CurrentPasswordInvalid:
            raise ValidationError({'current_password': 'Current password is required and must be correct.'}) from None
        except account_management.EmailUnavailable:
            raise ValidationError({'email': 'This email address is unavailable.'}) from None
        except account_management.EmailVerificationRequired:
            raise ValidationError({'email': 'Use Change email address to verify your new email first.'}) from None
        except account_management.AccountAccessDenied:
            raise PermissionDenied from None
        return Response(AdminProfileSerializer(user).data)


@method_decorator(sensitive_post_parameters('current_password', 'password', 'password_confirm'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['AdminPasswordView'])
class AdminPasswordView(AuthenticationView):
    """HTTP adapter for Admin Password.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    permission_classes = [IsAdministrator]
    throttle_classes = [AccountMutationThrottle]

    def post(self, request):
        """Change the administrator's password and preserve the current session with
        Django's updated authentication hash.
        """
        serializer = AdminPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = account_management.change_admin_password(request.user.pk, **serializer.validated_data)
        except recovery.PasswordFormInvalid as exc:
            raise ValidationError(exc.errors) from None
        except account_management.AccountAccessDenied:
            raise PermissionDenied from None
        update_session_auth_hash(request._request, user)
        return Response({'detail': 'Password changed.'})


class StudentListPagination(PageNumberPagination):
    """Bound list-response size using the shared fifty-record page limit."""
    page_size = 50


@extend_schema_view(**ACCOUNT_SCHEMAS['AdminStudentListView'])
class AdminStudentListView(AuthenticationView):
    """HTTP adapter for Admin Student List.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    permission_classes = [IsAdministrator]

    def get(self, request):
        """Paginate student emails and SQL-derived activity labels without returning
        last-activity timestamps.
        """
        paginator = StudentListPagination()
        page = paginator.paginate_queryset(students_with_activity_status(), request)
        return paginator.get_paginated_response(StudentStatusSerializer(page, many=True).data)
