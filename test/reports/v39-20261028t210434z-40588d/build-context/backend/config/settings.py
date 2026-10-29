"""Backend environment configuration, session/CSRF policy, private media and centrally
supplied RAG settings.

Belongs to config.
"""

import os
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from .environment import (boolean_env, integer_env, list_env, login_rate_env,
                          origins_env, proxy_ssl_header_env)
from .openapi_settings import SPECTACULAR_SETTINGS

# Resolve storage and dotenv paths from this backend, independent of the shell directory.
BASE_DIR = Path(__file__).resolve().parent.parent

# Read this workspace's .env, preserving environment variables set by the caller.
load_dotenv(BASE_DIR.parent / '.env', override=False)

def required_env(name):
    """Require a nonblank environment value and name only the missing setting in errors,
    never its secret value.
    """
    value = os.environ.get(name)
    if not value or not value.strip():
        raise ImproperlyConfigured(f'{name} must be set in the environment or project .env.')
    return value



# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = required_env('DJANGO_SECRET_KEY')

# Independent backend-only secret; never derive chat encryption from SECRET_KEY.
CHAT_ENCRYPTION_KEY = required_env('CHAT_ENCRYPTION_KEY')
# Keeping the key outside PostgreSQL prevents a database-only disclosure from
# also providing the decryption secret. Backend/key compromise is a separate risk.
# Back up this key separately: a database backup alone cannot recover encrypted chats.
try:
    Fernet(CHAT_ENCRYPTION_KEY)
except (ValueError, TypeError):
    raise ImproperlyConfigured('CHAT_ENCRYPTION_KEY must be a valid Fernet key.') from None

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = boolean_env('DJANGO_DEBUG', False)

ALLOWED_HOSTS = list_env('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1' if DEBUG else '')

# Origins include scheme/port; host validation above deliberately uses hostnames.
# A blank production allowlist grants no cross-origin access.
CORS_ALLOWED_ORIGINS = origins_env('CORS_ALLOWED_ORIGINS', 'http://localhost:5173' if DEBUG else '')
CSRF_TRUSTED_ORIGINS = origins_env('CSRF_TRUSTED_ORIGINS', 'http://localhost:5173' if DEBUG else '')
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r'^/api/'

# Login budgets use cache-backed IP identifiers, never submitted credentials.
# Django's default cache is process-local; multi-process deployments need shared storage.
LOGIN_THROTTLE_RATE = login_rate_env()


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'drf_spectacular',
    'drf_spectacular_sidecar',
    'corsheaders',
    'accounts.apps.AccountsConfig',
    'knowledge.apps.KnowledgeConfig',
    'chat.apps.ChatConfig',
    'qa.apps.QaConfig',
]

AUTH_USER_MODEL = 'accounts.User'

REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    # Zero is the safe direct-connection default. A nonzero count requires
    # trusted proxies that strip/overwrite client-supplied forwarding headers.
    'NUM_PROXIES': integer_env('DRF_NUM_PROXIES', 0),
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
}

# Session cookies authenticate the browser, while CSRF proves a mutation came
# from the expected browser origin. Public login/registration/reset views enforce
# CSRF explicitly because anonymous SessionAuthentication skips that check.

# Local HTTP works with DEBUG=True; deployed sessions require HTTPS.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = boolean_env('SESSION_COOKIE_SECURE', not DEBUG)
CSRF_COOKIE_SECURE = boolean_env('CSRF_COOKIE_SECURE', not DEBUG)
SECURE_SSL_REDIRECT = boolean_env('SECURE_SSL_REDIRECT', not DEBUG)
SECURE_PROXY_SSL_HEADER = proxy_ssl_header_env()
USE_X_FORWARDED_HOST = boolean_env('USE_X_FORWARDED_HOST', False)
# Start HSTS only after HTTPS is verified; subdomain/preload commitments need
# deliberate deployment decisions rather than development defaults.
SECURE_HSTS_SECONDS = integer_env('SECURE_HSTS_SECONDS', 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = boolean_env('SECURE_HSTS_INCLUDE_SUBDOMAINS', False)
SECURE_HSTS_PRELOAD = boolean_env('SECURE_HSTS_PRELOAD', False)

MIDDLEWARE = [
    # Outermost so failures in any API middleware cannot reach clients as debug HTML.
    # The boundary retains CORS/security headers already present on a failed response.
    'config.middleware.ApiFailureResponseMiddleware',
    'django.middleware.security.SecurityMiddleware',
    # Must wrap API/error responses and precede CommonMiddleware for preflights.
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Activity tracking needs request.user, so it follows AuthenticationMiddleware.
    'accounts.middleware.AuthenticatedActivityMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Django tests use a separate test_<NAME> database.
# That test database needs pgvector enabled before the existing vector migrations run.
# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': required_env('DB_NAME'),
        'USER': required_env('DB_USER'),
        'PASSWORD': required_env('DB_PASSWORD'),
        'HOST': os.environ.get('DB_HOST', 'localhost'),
        'PORT': os.environ.get('DB_PORT', '5432'),
        'OPTIONS': {'connect_timeout': 5},
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = 'static/'

# Private source storage. MEDIA_URL is configuration only; no public serving route.
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/private-media/'
# Inclusive decimal upload cap (1 MB = 1,000,000 bytes); archive/parser budgets are separate.
KNOWLEDGE_MAX_FILE_BYTES = 200 * 1000 * 1000

# Backend-only embedding inputs, validated when the service is explicitly called.
# Earlier APIs and mocked tests can run without an OpenAI key.
OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', '')
EMBEDDING_MODEL = os.environ.get('EMBEDDING_MODEL', '')

# Tier 1/Tier 2 generation is explicitly invoked; require a model supporting Responses
# structured outputs. Earlier APIs can operate with this setting left blank.
OPENAI_CHAT_MODEL = os.environ.get('OPENAI_CHAT_MODEL', '')

# Parsed/validated by qa.retrieval_config when retrieval is explicitly called.
# An empty distance cutoff disables filtering; it is not an evidence threshold.
RETRIEVAL_TOP_K = os.environ.get('RETRIEVAL_TOP_K')
RETRIEVAL_MAX_DISTANCE = os.environ.get('RETRIEVAL_MAX_DISTANCE', '')

# Legacy diagnostic threshold, validated by qa.routing_config for compatibility.
# All usable top-k candidates reach the model's whole-question support decision.
ROUTING_MIN_SIMILARITY = os.environ.get('ROUTING_MIN_SIMILARITY')

# Bounded multi-turn excerpts. Parsed and validated centrally by qa.context_config.
CHAT_CONTEXT_MAX_MESSAGES = os.environ.get('CHAT_CONTEXT_MAX_MESSAGES')
CHAT_CONTEXT_MAX_CHARACTERS = os.environ.get('CHAT_CONTEXT_MAX_CHARACTERS')
CHAT_CONTEXT_MAX_MESSAGE_CHARACTERS = os.environ.get('CHAT_CONTEXT_MAX_MESSAGE_CHARACTERS')
CHAT_CONTEXT_RETRIEVAL_CHARACTERS = os.environ.get('CHAT_CONTEXT_RETRIEVAL_CHARACTERS')


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

# EMAIL_BACKEND is an environment input, not Django's deprecated setting.
# The development console mailer prints message bodies, including codes/reset links.
registration_email_backend = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend' if DEBUG
    else 'django.core.mail.backends.smtp.EmailBackend',
)
MAILERS = {'default': {'BACKEND': registration_email_backend}}
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@curriculumai.local')

if registration_email_backend == 'django.core.mail.backends.console.EmailBackend' and not DEBUG:
    raise ImproperlyConfigured('Console email is for DEBUG=True local development only.')
if registration_email_backend == 'django.core.mail.backends.smtp.EmailBackend':
    DEFAULT_FROM_EMAIL = required_env('DEFAULT_FROM_EMAIL')
    MAILERS['default']['OPTIONS'] = {
        'host': required_env('EMAIL_HOST'),
        'port': int(os.environ.get('EMAIL_PORT', '587')),
        'username': os.environ.get('EMAIL_HOST_USER', ''),
        'password': os.environ.get('EMAIL_HOST_PASSWORD', ''),
        'use_tls': os.environ.get('EMAIL_USE_TLS', 'True').lower() == 'true',
        'use_ssl': os.environ.get('EMAIL_USE_SSL', 'False').lower() == 'true',
        'timeout': int(os.environ.get('EMAIL_TIMEOUT', '10')),
    }

# Reset links use a trusted configured destination, never the request Host header.
PASSWORD_RESET_TIMEOUT = 60 * 60
PASSWORD_RESET_CONFIRM_URL = (
    os.environ.get('PASSWORD_RESET_CONFIRM_URL', 'http://127.0.0.1:8000/api/auth/password-reset/confirm/')
    if DEBUG else required_env('PASSWORD_RESET_CONFIRM_URL')
)
reset_destination = urlsplit(PASSWORD_RESET_CONFIRM_URL)
if (reset_destination.scheme not in ('http', 'https') or not reset_destination.netloc
        or reset_destination.username or reset_destination.password
        or reset_destination.query or reset_destination.fragment
        or (not DEBUG and reset_destination.scheme != 'https')):
    raise ImproperlyConfigured('PASSWORD_RESET_CONFIRM_URL must be an absolute URL without query, fragment or credentials; production requires HTTPS.')
