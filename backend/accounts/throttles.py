"""MVP cache-based request throttles; these are abuse safeguards rather than a distributed
rate-limit guarantee.

Belongs to accounts.
"""

from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class LoginThrottle(SimpleRateThrottle):
    """Dedicated IP login budget, compatible with a future shared Django cache.

    No email, password or account-existence lookup enters the key. All attempts
    count equally; production needs shared cache plus proxy/edge rate controls.
    """
    scope = 'login'

    def get_rate(self):
        """Read the centrally validated rate so deployments can tune the abuse budget."""
        return settings.LOGIN_THROTTLE_RATE

    def get_cache_key(self, request, view):
        """Identify a client according to the explicitly configured proxy trust count."""
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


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


class PasswordChangeCodeThrottle(AccountMutationThrottle):
    """Limit mailbox sends per authenticated account, in addition to resend cooldown."""
    scope = 'account_password_code'
    rate = '10/hour'


class AdminEmailCodeThrottle(AccountMutationThrottle):
    """Limit replacement-mailbox sends per administrator alongside the durable cooldown."""
    scope = 'admin_email_code'
    rate = '10/hour'


class StudentEmailCodeThrottle(PasswordChangeCodeThrottle):
    """Reuse the existing student verification send budget for replacement email proof.

    Keeping its account-scoped cache key preserves the budget during deployment.
    The retired password-code endpoint cannot send mail or bypass password checks.
    """
