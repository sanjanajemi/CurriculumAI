"""Session/CSRF-protected adapters for the administrator's own email-change flow.

Password checking, mailbox proof, locks and uniqueness live in admin_account.
The browser receives safe receipts; password grants remain in server sessions.
"""
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from rest_framework.exceptions import APIException, PermissionDenied, Throttled, ValidationError
from rest_framework.response import Response

from . import account_management, admin_account, registration
from .api_schema import ACCOUNT_SCHEMAS
from .permissions import IsAdministrator
from .serializers import (
    AdminCurrentPasswordSerializer, AdminEmailCodeSerializer,
    AdminProfileSerializer, RegistrationEmailSerializer,
)
from .throttles import AccountMutationThrottle, AdminEmailCodeThrottle
from .views import AuthenticationView


class AdminEmailChangeBoundary(AuthenticationView):
    """Enforce admin ownership/CSRF and translate failures without exposing internals."""
    permission_classes = [IsAdministrator]
    throttle_classes = [AccountMutationThrottle]

    def handle_exception(self, exc):
        """Keep safe field errors, cooldowns and restart guidance; redact unexpected failures."""
        if isinstance(exc, account_management.CurrentPasswordInvalid):
            exc = ValidationError({'current_password': 'The password you entered is incorrect.'})
        elif isinstance(exc, account_management.AccountAccessDenied):
            exc = PermissionDenied()
        elif isinstance(exc, account_management.EmailUnavailable):
            exc = ValidationError({'email': 'This email address is unavailable.'})
        elif isinstance(exc, admin_account.SameEmail):
            exc = ValidationError({'email': 'Choose a different email address from your current email.'})
        elif isinstance(exc, admin_account.PasswordProofRequired):
            exc = APIException('Confirm your current password again to continue.', code='password_confirmation_required')
            exc.status_code = 409
        elif isinstance(exc, registration.InvalidVerification):
            exc = ValidationError({'code': 'Code is invalid, expired or has reached the attempt limit. Request a new code.'})
        elif isinstance(exc, registration.ResendTooSoon):
            exc = Throttled(wait=exc.wait)
        elif isinstance(exc, registration.EmailDeliveryUnavailable):
            exc = APIException('Verification email could not be sent. Please try again shortly.')
            exc.status_code = 503
        return super().handle_exception(exc)


@method_decorator(sensitive_post_parameters('current_password'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['AdminEmailConfirmPasswordView'])
class AdminEmailConfirmPasswordView(AdminEmailChangeBoundary):
    """Establish bounded password proof for this browser, without changing the account."""

    def post(self, request):
        """Verify Django password proof; rotate the session and store only the server grant."""
        serializer = AdminCurrentPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        grant = admin_account.confirm_password(request.user.pk, **serializer.validated_data)
        request.session.cycle_key()
        request.session[admin_account.EMAIL_CHANGE_SESSION_KEY] = grant
        return Response({'detail': 'Password confirmed. Enter your new email address.'})


@extend_schema_view(**ACCOUNT_SCHEMAS['AdminEmailRequestCodeView'])
class AdminEmailRequestCodeView(AdminEmailChangeBoundary):
    """Verify the replacement mailbox with existing code expiry/cooldown safeguards."""
    throttle_classes = [AccountMutationThrottle, AdminEmailCodeThrottle]

    def post(self, request):
        """Send only to the validated NEW email, requiring the browser's prior password proof."""
        serializer = RegistrationEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        receipt = admin_account.request_email_code(request.user.pk,
            request.session.get(admin_account.EMAIL_CHANGE_SESSION_KEY), **serializer.validated_data)
        return Response(receipt, status=202)


@method_decorator(sensitive_post_parameters('code'), name='dispatch')
@extend_schema_view(**ACCOUNT_SCHEMAS['AdminEmailVerifyView'])
class AdminEmailVerifyView(AdminEmailChangeBoundary):
    """The only email-change completion endpoint; no unverified recipient can be committed."""

    def post(self, request):
        """Consume the stored replacement-mailbox challenge and preserve this owner session."""
        serializer = AdminEmailCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = admin_account.verify_and_change_email(request.user.pk,
            request.session.get(admin_account.EMAIL_CHANGE_SESSION_KEY), **serializer.validated_data)
        request.session.pop(admin_account.EMAIL_CHANGE_SESSION_KEY, None)
        return Response(AdminProfileSerializer(user).data)
