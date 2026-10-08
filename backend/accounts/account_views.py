"""HTTP adapters for password recovery, student deletion and safe administrator account
information.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from django.contrib.auth import logout, update_session_auth_hash
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from .api_schema import ACCOUNT_SCHEMAS
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from . import account_management, recovery
from .permissions import IsAdministrator, IsStudent
from .selectors import students_with_activity_status
from .serializers import (
    AdminPasswordSerializer, AdminProfileSerializer, AdminProfileUpdateSerializer,
    DeleteAccountSerializer, RegistrationEmailSerializer, ResetLinkSerializer,
    ResetPasswordSerializer, StudentStatusSerializer,
)
from .throttles import AccountMutationThrottle, PasswordResetConfirmThrottle, PasswordResetRequestThrottle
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
@extend_schema_view(**ACCOUNT_SCHEMAS['PasswordResetConfirmView'])
class PasswordResetConfirmView(PublicCsrfView):
    """HTTP adapter for Password Reset Confirm.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    throttle_classes = [PasswordResetConfirmThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        """Add no-referrer protection so a reset-link token is not forwarded as a
        navigation referrer.
        """
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Referrer-Policy'] = 'no-referrer'
        return response

    def get(self, request):
        """Validate the supplied reset-link credentials without changing a password or
        exposing account details.
        """
        serializer = ResetLinkSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            recovery.check_reset_link(**serializer.validated_data)
        except recovery.InvalidResetLink:
            raise ValidationError({'detail': 'Invalid or expired password reset link.'}) from None
        return Response({'detail': 'Reset link is valid. Submit and confirm a new password.'})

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


@method_decorator(sensitive_post_parameters('current_password'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['DeleteAccountView'])
class DeleteAccountView(AuthenticationView):
    """HTTP adapter for Delete Account.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    permission_classes = [IsStudent]
    throttle_classes = [AccountMutationThrottle]

    def delete(self, request):
        """Require explicit confirmation and current-password proof for the authenticated
        student's own account deletion.
        """
        serializer = DeleteAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            account_management.delete_student_account(request.user.pk, serializer.validated_data['current_password'])
        except account_management.CurrentPasswordInvalid:
            raise ValidationError({'current_password': 'Current password is incorrect.'}) from None
        except account_management.AccountAccessDenied:
            raise PermissionDenied from None
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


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
