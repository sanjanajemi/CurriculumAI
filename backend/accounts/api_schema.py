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
    StudentAccountSerializer, StudentEmailUpdateSerializer, StudentPasswordChangeSerializer,
    PasswordCodeReceiptSerializer,
    AdminCurrentPasswordSerializer, AdminEmailCodeSerializer,
    StudentPasswordChangedSerializer,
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
    'DeleteAccountView': {
        'get': operation('Accounts', 'Read your account settings', 'student',
            response=StudentAccountSerializer, errors=(403, 503)),
        'patch': operation('Accounts', 'Legacy email update — use verified email change', 'student',
            request=StudentEmailUpdateSerializer, status=400, write=True,
            errors=(403, 429, 503), description='Compatibility route only. Email updates are rejected; confirm your password and verify the replacement mailbox through /account/email/.'),
        'delete': operation('Accounts', 'Schedule account deletion with a two-minute undo window', 'student',
            request=DeleteAccountSerializer, response=StudentAccountSerializer, status=202, write=True,
            errors=(400, 403, 429, 503),
            description='Requires confirm=true and current_password. Keeps the session during the two-minute grace period. The backend worker later deletes the account and owned chats. Repeating does not extend the deadline. Administrators are denied.'),
    },
    'UndoAccountDeletionView': {'post': operation('Accounts', 'Undo pending account deletion', 'student',
        request=None, response=StudentAccountSerializer, write=True, errors=(403, 409, 429, 503),
        description='Only before the server deadline; cannot restore a permanently deleted account.')},
    'StudentPasswordCodeView': {'post': operation('Accounts', 'Retired password-code request', 'student',
        request=None, status=410, write=True, errors=(403, 429, 503),
        description='No email is sent. Normal authenticated password changes now require current_password; old mailbox access is not required.')},
    'StudentPasswordView': {'post': operation('Accounts', 'Change your password using current-password proof', 'student',
        request=StudentPasswordChangeSerializer, response=StudentPasswordChangedSerializer, write=True, errors=(400, 403, 409, 429, 503),
        description='Requires the current password and a matching, different new password satisfying Django policy. Records the genuine password-change time, preserves this session and invalidates others. No email code. Pending deletion must be undone first.')},
    'StudentEmailConfirmPasswordView': {'post': operation('Accounts', 'Confirm your password before changing email', 'student',
        request=AdminCurrentPasswordSerializer, write=True, errors=(400, 403, 409, 429, 503),
        description='Twenty-minute browser-bound password proof, stored in the server session only. Does not change email. Student owner only.')},
    'StudentEmailRequestCodeView': {'post': operation('Accounts', 'Verify your replacement email mailbox', 'student',
        request=RegistrationEmailSerializer, response=PasswordCodeReceiptSerializer, status=202, write=True,
        errors=(400, 403, 409, 429, 503),
        description='Requires prior current-password confirmation in this browser. Sends only to the NEW email: hashed six-digit code, ten-minute expiry, sixty-second cooldown, five incorrect attempts. Old mailbox access is not required.')},
    'StudentEmailVerifyView': {'post': operation('Accounts', 'Complete your verified email change', 'student',
        request=AdminEmailCodeSerializer, response=StudentAccountSerializer, write=True,
        errors=(400, 403, 409, 429, 503),
        description='Consumes both password and mailbox proofs, atomically updates the same student and preserves role/conversation ownership/session. Client account IDs cannot change the owner.')},
    'AdminProfileView': {
        'get': operation('Administration', 'Read the administrator profile', 'administrator', response=AdminProfileSerializer, errors=(403, 429, 503)),
        'patch': operation('Administration', 'Update optional administrator phone information', 'administrator',
            request=AdminProfileUpdateSerializer, response=AdminProfileSerializer, write=True, errors=(400, 403, 429, 503),
            description='Retains phone_number backend support only; it is not a recovery mechanism. Email writes are rejected: use the password-confirmed replacement-mailbox verification flow. Password-change timestamps appear only in the own-profile response.'),
    },
    'AdminPasswordView': {'post': operation('Administration', 'Change the administrator password', 'administrator',
        request=AdminPasswordSerializer, write=True, errors=(400, 403, 429, 503),
        description='Requires the current password and a valid different matching password pair. No email code is required. Records password_changed_at and preserves this authenticated session using Django session hash rotation.')},
    'AdminEmailConfirmPasswordView': {'post': operation('Administration', 'Confirm your password before changing email', 'administrator',
        request=AdminCurrentPasswordSerializer, write=True, errors=(400, 403, 429, 503),
        description='Creates twenty-minute password proof bound to the session owner and current password. The grant is stored in the server session, never returned. Does not change email.')},
    'AdminEmailRequestCodeView': {'post': operation('Administration', 'Verify ownership of your replacement email', 'administrator',
        request=RegistrationEmailSerializer, response=PasswordCodeReceiptSerializer, status=202, write=True,
        errors=(400, 403, 409, 429, 503),
        description='Requires prior password confirmation in this browser. Sends a hashed six-digit challenge to the NEW email only: ten-minute code expiry, sixty-second resend cooldown, five incorrect attempts. Old-mailbox access is not required. Account remains unchanged.')},
    'AdminEmailVerifyView': {'post': operation('Administration', 'Complete your verified email change', 'administrator',
        request=AdminEmailCodeSerializer, response=AdminProfileSerializer, write=True,
        errors=(400, 403, 409, 429, 503),
        description='Requires both browser-bound password proof and the replacement-mailbox code. Atomically changes the same user email, preserves role/permissions/session, rechecks uniqueness and consumes temporary state. No client user ID or unverified email is accepted.')},
    'AdminStudentListView': {'get': operation('Administration', 'List safe student activity labels', 'administrator',
        response=page_serializer('StudentStatusPage', StudentStatusSerializer), parameters=(PAGE,), errors=(403, 404, 503),
        description='Returns only student email and Active/Inactive status. No last_activity_at, user identifiers, conversations or decrypted messages are exposed.')},
}
