"""Parse deployment inputs without echoing their values in configuration errors.

Settings uses these small helpers to reject malformed security configuration
instead of silently enabling an unsafe or surprising fallback.
"""
import os
import re
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


def boolean_env(name, default):
    """Read an explicit boolean; absent/blank values use the documented default."""
    value = os.environ.get(name, '').strip().lower()
    if not value:
        return default
    if value in ('true', '1', 'yes', 'on'):
        return True
    if value in ('false', '0', 'no', 'off'):
        return False
    raise ImproperlyConfigured(f'{name} must be a boolean.')


def list_env(name, default=''):
    """Read a comma-separated allowlist, trimming empty entries and duplicates."""
    return list(dict.fromkeys(part.strip() for part in os.environ.get(name, default).split(',') if part.strip()))


def origins_env(name, default=''):
    """Require exact HTTP(S) origins; wildcard, credential and path entries are rejected."""
    origins = list_env(name, default)
    for origin in origins:
        try:
            parsed = urlsplit(origin)
            valid = (parsed.scheme in ('http', 'https') and parsed.hostname and parsed.netloc
                     and not parsed.username and not parsed.password and not parsed.path
                     and not parsed.query and not parsed.fragment and '*' not in origin
                     and not any(character.isspace() for character in origin))
            parsed.port  # Access validates malformed/out-of-range port numbers.
        except ValueError:
            valid = False
        if not valid:
            raise ImproperlyConfigured(f'{name} must contain exact HTTP/HTTPS origins without paths or wildcards.')
    return origins


def integer_env(name, default, *, minimum=0):
    """Read an integer above a bound, used for HSTS durations and trusted proxy counts."""
    value = os.environ.get(name, '').strip()
    if not value:
        return default
    if not value.isascii() or not value.isdecimal() or int(value) < minimum:
        raise ImproperlyConfigured(f'{name} must be an integer at least {minimum}.')
    return int(value)


def login_rate_env():
    """Read a positive DRF rate; prevent accidental throttle disabling or malformed units."""
    value = os.environ.get('LOGIN_THROTTLE_RATE', '10/min').strip()
    if not re.fullmatch(r'[1-9][0-9]*/(?:s|sec|second|m|min|minute|h|hour|d|day)', value):
        raise ImproperlyConfigured('LOGIN_THROTTLE_RATE must be a positive rate such as 10/min.')
    return value


def proxy_ssl_header_env():
    """Opt in to a trusted proxy's HTTPS indicator; direct requests trust no such header.

    The proxy must overwrite/strip incoming copies and the backend must be
    inaccessible directly. Configuration alone cannot establish that trust.
    """
    value = os.environ.get('SECURE_PROXY_SSL_HEADER', '').strip()
    if not value:
        return None
    parts = [part.strip() for part in value.split(',')]
    if len(parts) != 2 or not re.fullmatch(r'HTTP_[A-Z0-9_]+', parts[0]) or parts[1] != 'https':
        raise ImproperlyConfigured('SECURE_PROXY_SSL_HEADER must be a trusted header name followed by ,https.')
    return tuple(parts)
