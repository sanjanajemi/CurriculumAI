"""OpenAPI contracts for existing session, registration and account endpoints.

Response-only serializers describe manually assembled dictionaries; they never
participate in authentication, validation or account creation.
"""
from drf_spectacular.utils import OpenApiExample, OpenApiParameter
from rest_framework import serializers

from config.schema import DetailSerializer, PAGE, operation, page_serializer
from .serializers import (
    AdminPasswordSerializer, AdminProfileSerializer, AdminProfileUpdateSerializer,
    CompleteRegistrationSerializer, CurrentUserSerializer, DeleteAccountSerializer,
    LoginSerializer, RegistrationEmailSerializer, ResetPasswordSerializer,
    StudentStatusSerializer, VerifyCodeSerializer,
)


class CsrfTokenSerializer(serializers.Serializer):
    """Browser token; the CSRF cookie must also be retained by the client."""
    csrfToken = serializers.CharField()


class SessionLoginSerializer(CsrfTokenSerializer):
    """Safe identity and newly rotated CSRF token after session login."""
    user = CurrentUserSerializer()


class RegisteredSessionSerializer(SessionLoginSerializer):
    """Registration completion creates the account and authenticates this browser."""
    detail = serializers.CharField()


LOGIN_EXAMPLE = OpenApiExample('Email-only login', request_only=True, value={
    'email': 'student@example.com', 'password': '<your password>',
})
EMAIL_EXAMPLE = OpenApiExample('Student email', request_only=True, value={'email': 'student@example.com'})
AUTH_SCHEMAS = {
    'CsrfView': {'get': operation('Authentication', 'Obtain a CSRF token', 'public',
        response=CsrfTokenSerializer, errors=(503,),
        description='Retain the CSRF cookie and send the returned token as X-CSRFToken on mutations. No account is required.')},
    'LoginView': {'post': operation('Authentication', 'Log in with email and password', 'public',
        request=LoginSerializer, response=SessionLoginSerializer, write=True,
        errors=(400, 401, 403, 429, 503), examples=(LOGIN_EXAMPLE,),
        description='Creates a Django session and rotates CSRF. Invalid credentials use one generic error. Dedicated configurable IP throttling applies; no username or bearer token is used.')},
    'LogoutView': {'post': operation('Authentication', 'End the current session', 'authenticated',
        response=None, status=204, write=True, errors=(403, 503))},
    'MeView': {'get': operation('Authentication', 'Read the current safe account identity', 'authenticated',
        response=CurrentUserSerializer, errors=(403, 503))},
    'RequestRegistrationCodeView': {'post': operation('Registration', 'Request an email verification code', 'public',
        request=RegistrationEmailSerializer, status=202, write=True, errors=(400, 403, 429, 503), examples=(EMAIL_EXAMPLE,),
        description='Does not create a User. A hashed six-digit code expires after ten minutes; resend cooldown is sixty seconds. The acknowledgement does not disclose whether an email already exists.')},
    'VerifyRegistrationCodeView': {'post': operation('Registration', 'Verify the emailed code in this browser', 'public',
        request=VerifyCodeSerializer, write=True, errors=(400, 403, 429, 503),
        examples=(OpenApiExample('Synthetic verification code', request_only=True,
            value={'email': 'student@example.com', 'code': '000000'}),),
        description='A maximum of five incorrect attempts is allowed. Verification establishes a short-lived browser-session grant; retain the cookies for completion. The example code is not usable.')},
    'CompleteRegistrationView': {'post': operation('Registration', 'Create a verified student account and log in', 'public',
        request=CompleteRegistrationSerializer, response=RegisteredSessionSerializer, status=201, write=True,
        errors=(400, 403, 429, 503),
        description='Requires successful email verification in the same browser session. Matching passwords must satisfy Django password policy. Consumes the grant, creates the account and automatically authenticates it; returns safe identity and a fresh CSRF token.')},
}

RESET_PARAMETERS = [
    OpenApiParameter('uid', str, required=True, description='Opaque account identifier from the emailed reset link; never log or share the link.'),
    OpenApiParameter('token', str, required=True, description='Secret reset token from email. Avoid analytics, referrers and access-log disclosure.'),
]
ACCOUNT_SCHEMAS = {
    'PasswordResetRequestView': {'post': operation('Accounts', 'Request a password reset email', 'public',
        request=RegistrationEmailSerializer, status=202, write=True, errors=(400, 403, 429, 503), examples=(EMAIL_EXAMPLE,),
        description='Returns a generic acknowledgement for existing and unknown accounts. Tokens are only delivered through configured email; responses never contain a reset link.')},
    'PasswordResetConfirmView': {
        'get': operation('Accounts', 'Validate an emailed password reset link', 'public',
            parameters=RESET_PARAMETERS, errors=(400, 429, 503),
            description='Checks the uid/token without changing a password. Response is non-cacheable with a no-referrer policy. Tokens must not be published in documentation or logs.'),
        'post': operation('Accounts', 'Set a new password using a reset link', 'public',
            request=ResetPasswordSerializer, write=True, errors=(400, 403, 429, 503),
            description='Requires the emailed uid/token and matching passwords satisfying policy. Existing sessions are invalidated; log in with the new password afterward.'),
    },
    'DeleteAccountView': {'delete': operation('Accounts', 'Permanently delete the student account', 'student',
        request=DeleteAccountSerializer, response=None, status=204, write=True, errors=(400, 403, 429, 503),
        description='Requires confirm=true and the current password. Deletes the student and owned conversation history, and ends the session. Administrators cannot use this endpoint.')},
    'AdminProfileView': {
        'get': operation('Administration', 'Read the administrator profile', 'administrator', response=AdminProfileSerializer, errors=(403, 429, 503)),
        'patch': operation('Administration', 'Update the administrator email or phone', 'administrator',
            request=AdminProfileUpdateSerializer, response=AdminProfileSerializer, write=True, errors=(400, 403, 429, 503),
            description='Submit at least email or phone_number. An email change requires current_password; credentials are never returned.'),
    },
    'AdminPasswordView': {'post': operation('Administration', 'Change the administrator password', 'administrator',
        request=AdminPasswordSerializer, write=True, errors=(400, 403, 429, 503),
        description='Requires the current password and a valid matching password pair. Preserves this authenticated session using Django session hash rotation.')},
    'AdminStudentListView': {'get': operation('Administration', 'List safe student activity labels', 'administrator',
        response=page_serializer('StudentStatusPage', StudentStatusSerializer), parameters=(PAGE,), errors=(403, 404, 503),
        description='Returns only student email and Active/Inactive status. No last_activity_at, user identifiers, conversations or decrypted messages are exposed.')},
}
