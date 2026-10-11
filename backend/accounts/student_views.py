"""Student-owned email-change HTTP adapters using session, CSRF and shared proof logic.

Only request.user selects the owner. Role-specific services enforce active student
access, locks and pending-deletion rules; receipts contain no credentials or codes.
"""
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from rest_framework.response import Response

from . import student_account
from .account_views import StudentAccountBoundary
from .api_schema import ACCOUNT_SCHEMAS
from .serializers import AdminCurrentPasswordSerializer, AdminEmailCodeSerializer, RegistrationEmailSerializer, StudentAccountSerializer
from .throttles import AccountMutationThrottle, StudentEmailCodeThrottle


@method_decorator(sensitive_post_parameters('current_password'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['StudentEmailConfirmPasswordView'])
class StudentEmailConfirmPasswordView(StudentAccountBoundary):
    """Create browser-bound password proof; never return the opaque server grant."""
    current_password_error = 'The password you entered is incorrect.'

    def post(self, request):
        """Verify the student's current password and rotate this browser's session key."""
        serializer = AdminCurrentPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        grant = student_account.confirm_email_password(request.user.pk, **serializer.validated_data)
        request.session.cycle_key()
        request.session[student_account.EMAIL_CHANGE_SESSION_KEY] = grant
        return Response({'detail': 'Password confirmed. Enter your new email address.'})


@extend_schema_view(**ACCOUNT_SCHEMAS['StudentEmailRequestCodeView'])
class StudentEmailRequestCodeView(StudentAccountBoundary):
    """Deliver the NEW-mailbox challenge with durable cooldown and account send budgets."""
    throttle_classes = [AccountMutationThrottle, StudentEmailCodeThrottle]

    def post(self, request):
        """Validate the new email but do not change the account until code completion."""
        serializer = RegistrationEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receipt = student_account.request_email_code(request.user.pk,
            request.session.get(student_account.EMAIL_CHANGE_SESSION_KEY), **serializer.validated_data)
        return Response(receipt, status=202)


@method_decorator(sensitive_post_parameters('code'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['StudentEmailVerifyView'])
class StudentEmailVerifyView(StudentAccountBoundary):
    """Commit only a password-confirmed replacement mailbox, retaining owned history."""

    def post(self, request):
        """Consume the challenge and browser grant; return refreshed safe owner details."""
        serializer = AdminEmailCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = student_account.verify_and_change_email(request.user.pk,
            request.session.get(student_account.EMAIL_CHANGE_SESSION_KEY), **serializer.validated_data)
        request.session.pop(student_account.EMAIL_CHANGE_SESSION_KEY, None)
        return Response(StudentAccountSerializer(student_account.account_details(user)).data)
