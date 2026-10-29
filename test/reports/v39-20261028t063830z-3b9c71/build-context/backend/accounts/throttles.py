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
    """IP-scoped registration send budget, separate from the mailbox cooldown."""
    scope = 'registration_request'
    rate = '10/hour'

    def get_cache_key(self, request, view):
        """Build the IP-scoped throttle key; local configuration does not trust
        client-supplied forwarding headers.
        """
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class RegistrationVerifyThrottle(RegistrationRequestThrottle):
    """IP-scoped budget for registration-code verification attempts."""
    scope = 'registration_verify'
    rate = '30/min'


class RegistrationCompleteThrottle(RegistrationRequestThrottle):
    """IP-scoped budget for verified account creation attempts."""
    scope = 'registration_complete'
    rate = '10/hour'


class PasswordResetRequestThrottle(RegistrationRequestThrottle):
    """IP-scoped reset-request budget with a separate email-keyed cooldown."""
    scope = 'password_reset_request'
    rate = '10/hour'


class PasswordResetConfirmThrottle(RegistrationRequestThrottle):
    """Shared IP budget for reset-proof checks and password completion."""
    scope = 'password_reset_confirm'
    rate = '30/min'


class AccountMutationThrottle(RegistrationRequestThrottle):
    """Account-scoped mutation budget; read-only requests do not consume it."""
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
