"""Session authentication and email-verification HTTP endpoints with explicit
anonymous-request CSRF checks.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

import logging

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from drf_spectacular.utils import extend_schema_view
from .api_schema import AUTH_SCHEMAS
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import APIException, Throttled
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import registration
from .serializers import (
    CompleteRegistrationSerializer, CurrentUserSerializer, LoginSerializer,
    RegistrationEmailSerializer, VerifyCodeSerializer,
)
from .throttles import (
    LoginThrottle, RegistrationCompleteThrottle, RegistrationRequestThrottle, RegistrationVerifyThrottle,
)


logger = logging.getLogger(__name__)


class AccountUnavailable(APIException):
    """Controlled infrastructure failure without exposing credentials or internals."""
    status_code = 503
    default_detail = 'Account services are temporarily unavailable. Please try again later.'
    default_code = 'account_unavailable'


@method_decorator(never_cache, name='dispatch')
class AuthenticationView(APIView):
    """Shared non-cacheable authentication API base; session/CSRF rules remain explicit."""

    def handle_exception(self, exc):
        """Preserve expected validation/access errors; redact unexpected service failures.

        Passwords, SQL and exception text must never enter the response or this log.
        """
        if not isinstance(exc, (APIException, Http404, DjangoPermissionDenied)):
            logger.warning('Unexpected account service failure; returning a safe response.')
            exc = AccountUnavailable()
        return super().handle_exception(exc)


@extend_schema_view(**AUTH_SCHEMAS['CsrfView'])
class CsrfView(AuthenticationView):
    """HTTP adapter for Csrf.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        """Set/return a Django CSRF token for the browser before state-changing requests."""
        return Response({'csrfToken': get_token(request._request)})


@method_decorator(sensitive_post_parameters('password'), name='dispatch')
@extend_schema_view(**AUTH_SCHEMAS['LoginView'])
class LoginView(AuthenticationView):
    """HTTP adapter for Login.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        # SessionAuthentication skips CSRF for anonymous users. Login must not.
        """Enforce CSRF even for anonymous login, authenticate by email and rotate
        session/CSRF state on success.
        """
        SessionAuthentication().enforce_csrf(request)
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request=request._request, **serializer.validated_data)
        if user is None:
            return Response(
                {'detail': 'Invalid email or password.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        login(request._request, user)
        return Response({
            'user': CurrentUserSerializer(user).data,
            # Django rotates the CSRF secret at login; return a fresh token.
            'csrfToken': get_token(request._request),
        })


@extend_schema_view(**AUTH_SCHEMAS['LogoutView'])
class LogoutView(AuthenticationView):
    """HTTP adapter for Logout.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def post(self, request):
        """Clear the authenticated browser session and return an empty success response."""
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(**AUTH_SCHEMAS['MeView'])
class MeView(AuthenticationView):
    """HTTP adapter for Me.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    def get(self, request):
        """Return the authenticated caller's safe identity fields."""
        return Response(CurrentUserSerializer(request.user).data)


class PublicCsrfView(AuthenticationView):
    """Anonymous-capable API base with mandatory state-changing-request CSRF protection."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        """Enforce CSRF before processing public registration/reset requests because
        anonymous session authentication would otherwise skip it.
        """
        SessionAuthentication().enforce_csrf(request)
        super().initial(request, *args, **kwargs)


class RegistrationView(PublicCsrfView):
    """HTTP adapter for Registration.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    pass


@extend_schema_view(**AUTH_SCHEMAS['RequestRegistrationCodeView'])
class RequestRegistrationCodeView(RegistrationView):
    """HTTP adapter for Request Registration Code.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    throttle_classes = [RegistrationRequestThrottle]

    def post(self, request):
        """Request a challenge, translate cooldown/delivery errors and clear any old
        session grant while keeping the receipt generic.
        """
        serializer = RegistrationEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            registration.request_code(serializer.validated_data['email'])
        except registration.ResendTooSoon as exc:
            raise Throttled(wait=exc.wait) from None
        except registration.EmailDeliveryUnavailable:
            return Response(
                {'detail': 'Email delivery is temporarily unavailable. Please try again later.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        request.session.pop(registration.REGISTRATION_SESSION_KEY, None)
        return Response(
            {'detail': 'If registration is available, check your email for the next step.'},
            status=status.HTTP_202_ACCEPTED,
        )


@extend_schema_view(**AUTH_SCHEMAS['VerifyRegistrationCodeView'])
class VerifyRegistrationCodeView(RegistrationView):
    """HTTP adapter for Verify Registration Code.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    throttle_classes = [RegistrationVerifyThrottle]

    def post(self, request):
        """Verify a code, rotate the session identifier and retain the completion grant in
        server-managed session state.
        """
        serializer = VerifyCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            grant = registration.verify_code(**serializer.validated_data)
        except registration.InvalidVerification:
            return Response(
                {'detail': 'Invalid or expired verification code.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.session.cycle_key()
        request.session[registration.REGISTRATION_SESSION_KEY] = grant
        return Response({'detail': 'Email verified. Set your password to complete registration.'})


@method_decorator(sensitive_post_parameters('password', 'password_confirm'), name='dispatch')
@extend_schema_view(**AUTH_SCHEMAS['CompleteRegistrationView'])
class CompleteRegistrationView(RegistrationView):
    """HTTP adapter for Complete Registration.

    Validates the request and delegates business work to services; inherited
    permission/authentication rules remain the access boundary.
    """
    throttle_classes = [RegistrationCompleteThrottle]

    def post(self, request):
        """Consume the verified grant, create a student and establish a secure session.

        Django rotates the session/CSRF secrets. Return safe identity and the
        new CSRF token so the browser can make authenticated requests immediately.
        """
        serializer = CompleteRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = registration.complete_registration(
                data['email'], data['password'],
                request.session.get(registration.REGISTRATION_SESSION_KEY),
            )
        except registration.InvalidVerification:
            return Response(
                {'detail': 'Unable to complete registration. Verify your email again or log in.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        request.session.pop(registration.REGISTRATION_SESSION_KEY, None)
        # Verification plus password creation already establishes identity. Use
        # the existing session backend; never bypass the prior verification gate.
        login(request._request, user)
        return Response(
            {'user': CurrentUserSerializer(user).data, 'detail': 'Account created. You are now signed in.',
             'csrfToken': get_token(request._request)},
            status=status.HTTP_201_CREATED,
        )
