"""MVP cache-based request throttles; these are abuse safeguards rather than a distributed
rate-limit guarantee.

Belongs to accounts; see docs/VIVA_GUIDE.md for the end-to-end design.
"""

from rest_framework.throttling import SimpleRateThrottle


class RegistrationRequestThrottle(SimpleRateThrottle):
    """Endpoint-specific cache throttle for Registration Request.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'registration_request'
    rate = '10/hour'

    def get_cache_key(self, request, view):
        """Build the IP-scoped throttle key; local configuration does not trust
        client-supplied forwarding headers.
        """
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class RegistrationVerifyThrottle(RegistrationRequestThrottle):
    """Endpoint-specific cache throttle for Registration Verify.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'registration_verify'
    rate = '30/min'


class RegistrationCompleteThrottle(RegistrationRequestThrottle):
    """Endpoint-specific cache throttle for Registration Complete.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'registration_complete'
    rate = '10/hour'


class PasswordResetRequestThrottle(RegistrationRequestThrottle):
    """Endpoint-specific cache throttle for Password Reset Request.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'password_reset_request'
    rate = '10/hour'


class PasswordResetConfirmThrottle(RegistrationRequestThrottle):
    """Endpoint-specific cache throttle for Password Reset Confirm.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'password_reset_confirm'
    rate = '30/min'


class AccountMutationThrottle(RegistrationRequestThrottle):
    """Endpoint-specific cache throttle for Account Mutation.

    Rate/scope below define the MVP safeguard; this is not a cross-process rate-limit
    guarantee.
    """
    scope = 'account_mutation'
    rate = '30/min'

    def get_cache_key(self, request, view):
        """Skip read-only requests and throttle mutations per authenticated account rather
        than email input.
        """
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return None
        return self.cache_format % {'scope': self.scope, 'ident': request.user.pk}
