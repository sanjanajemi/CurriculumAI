# Backend Fix Pass 2

This pass aligns registration, protects login, prepares browser/deployment
configuration and documents clean-machine setup. Swagger, Docker and frontend
remain unstarted. No model, migration or Git-history changes are included.

## Registration and login

After the existing verified registration grant is consumed and the student
account is created, `POST /api/auth/register/complete/` now calls Django's
existing session login. It returns 201 with `user` (`id`, `email`, `role`),
`detail` and a fresh `csrfToken`. Password hashing, email verification and
session-bound grants stay unchanged. Django rotates the session/CSRF credentials;
the old session cannot be replayed to access the new account. The current
activity middleware records the newly authenticated request. No second login
request is required; failed verification/validation never authenticates a user.

`LoginThrottle` protects `/api/auth/login/`. `LOGIN_THROTTLE_RATE` controls the
positive request rate (default `10/min`; seconds/minutes/hours/days supported).
The cache holds IP-scoped keys and request timestamps only, never passwords,
emails or account-existence results. All requests count uniformly; incorrect
credentials retain the same generic 401 response. Budget exhaustion returns
429 with `Retry-After` before password authentication. Configure shared cache
storage for multiple production processes; DRF throttles are approximate
application safeguards, not distributed brute-force/DDoS guarantees.

## Environment configuration

`config/environment.py` validates boolean, list, origin, rate, integer and proxy
settings. Configuration errors identify names without echoing values.

| Setting | Default / meaning |
| --- | --- |
| `DJANGO_DEBUG` | False unless enabled for development |
| `DJANGO_ALLOWED_HOSTS` | localhost/127.0.0.1 in DEBUG; empty in production until configured |
| `CORS_ALLOWED_ORIGINS` | Exact comma-separated origins; localhost:5173 in DEBUG |
| `CSRF_TRUSTED_ORIGINS` | Independent exact-origin CSRF trust list; localhost:5173 in DEBUG |
| `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT` | Blank/absent derives False in DEBUG, True otherwise |
| `SECURE_PROXY_SSL_HEADER` | Blank means no trust; optional `HTTP_X_FORWARDED_PROTO,https` |
| `USE_X_FORWARDED_HOST` | False unless trusted deployment opts in |
| `DRF_NUM_PROXIES` | 0 for direct connections; explicitly configure trusted proxy count |
| `SECURE_HSTS_SECONDS` | 0 until HTTPS deployment has been verified |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD` | False unless deployment commits to these policies |
| `LOGIN_THROTTLE_RATE` | 10/minute per IP |

CORS uses the already-installed `django-cors-headers==4.9.0`, now pinned in
requirements and registered before CommonMiddleware. Exact allowlists apply to
API paths, credentials are allowed and `CORS_ALLOW_ALL_ORIGINS` is always False.
CSRF tokens are still mandatory: trusting an origin is not a CSRF exemption.
Future Vite integration should use localhost consistently and retain cookies
and the fresh CSRF tokens returned after login/registration.

Proxy settings are safe only when a trusted proxy overwrites incoming forwarded
headers and the backend cannot be reached directly. No proxy, HTTPS certificate,
cache server, frontend or deployment service is installed by this pass.

## Reproducibility and deployment

README now includes fresh Python setup, PostgreSQL role/database creation using
password prompts, server pgvector enablement, migrations/admin startup, separate
test databases and ingestion/deletion worker commands. Application/test roles
need neither PostgreSQL superuser nor database-creation privileges when those
databases are pre-provisioned and Django tests use `--keepdb`.

Production requires actual SMTP, HTTPS origins/reset destination, protected
secret configuration, shared throttling cache, supervised web/ingestion/deletion
processes and separately secured encryption-key backup/restore. Console email
prints codes/reset links and is development-only. Reset tokens must be redacted
from access logs; future reset pages should avoid third-party resources and
retain no-referrer/no-cache protection. Existing API privacy protections remain.

Remaining work before formal evaluation/deployment: choose real chat/SMTP
configuration, verify deployed proxy/cache/worker settings, test actual delivery
and backup restore, and calibrate/evaluate RAG on the approved corpus. These
operational tasks are not prerequisites for documenting the now-ready APIs with
Swagger/OpenAPI. That work still requires separate authorization.

## Verification

- All **602 tests passed**: 576 previous tests plus 26 new login, registration,
  environment/origin and HTTPS/proxy regressions. External calls remained mocked.
- The focused settings/login suite passed 24 tests. The README database recipe
  applied all migrations and passed six tests using a disposable test-only role
  without superuser or database-creation privileges.
- `manage.py check`, `makemigrations --check --dry-run` and `pip check` passed.
- `check --deploy --fail-level WARNING` passed under a representative production
  HTTPS/SMTP/proxy environment profile, without making live SMTP/API calls.
  This validates configuration; it does not deploy or verify actual TLS/mail.
- The real local development profile intentionally reports console-mail,
  DEBUG, HTTP-cookie/redirect and HSTS findings under `check --deploy`.
- No migrations, real secrets, frontend implementation or Git history changed.
  Existing Fix Pass 1 changes were preserved. Tests used only disposable
  PostgreSQL databases; their server and database directory were removed afterward.
