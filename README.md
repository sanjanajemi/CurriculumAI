# CurriculumAI

CurriculumAI is a two-tier question-answering application for Computer Programming
students studying Scala. React provides guest/student chat and an administrator
workspace. Django owns session authentication, encrypted history, source ingestion,
pgvector retrieval, grounded answers and clearly labelled external fallback answers.
See [PRODUCT.md](PRODUCT.md) for scope and [API documentation](backend/docs/OPENAPI.md)
for endpoint contracts and session/CSRF usage.

## Local Docker stack

Install Docker Desktop with Linux containers and Compose v2. From the repository
root, copy `.env.example` to `.env` **only if `.env` does not already exist**.
Fill its backend-only secrets locally. Never commit `.env` or copy it into the frontend.
Use `DJANGO_DEBUG=True`, `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1`, the supplied
local CORS/CSRF origins and HTTP cookie defaults. Configure:

```env
PASSWORD_RESET_CONFIRM_URL=http://localhost:5173/reset-password
EMBEDDING_MODEL=text-embedding-3-small
```

Keep your existing Django/Fernet keys stable. Set `OPENAI_API_KEY` and
`OPENAI_CHAT_MODEL` only in the backend environment for real AI calls. Quote `.env`
values containing `$` with single quotes so Compose does not interpolate them.
Do not publish expanded Compose configuration or container environment output.

```powershell
Set-Location C:\My_All_Projects\CurriculumAI
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps -a
```

- Application: <http://localhost:5173>
- Django API: <http://127.0.0.1:8000/api/schema/>
- Swagger UI: <http://127.0.0.1:8000/api/docs/>

Expected services: `db` healthy, `migrate` Exited (0), `backend`, `ingestion-worker`,
`deletion-worker` running, and `frontend` healthy. Django/workers wait for database
health and successful migrations. The frontend health check also checks its API
proxy. Startup may briefly show session-check feedback while Django starts.

CurriculumAI's administrator workspace is the React `/admin` page. Django's
separate backend `/admin/` portal is disabled; `createsuperuser` remains available.
Password-reset emails use browser-only URL fragments. React removes the proof
from the address bar, then sends it in JSON bodies to POST
`/api/auth/password-reset/validate/` and `/api/auth/password-reset/confirm/`.
Previously issued query links remain readable, but new links and API requests
keep reset credentials out of HTTP URLs and normal access logs.

The frontend image uses `npm ci`, builds the React app and runs Vite preview as a
non-root user. This is a simple **local academic setup**, not a production web
server deployment. Ports 5173/8000 bind to loopback; PostgreSQL has no host port.
No host `node_modules` or backend secrets are copied into the frontend image.

Browser JavaScript uses same-origin `/api/`. The frontend server proxies those
requests to Django over Docker's internal network. `http://backend:8000` is only
a server-side transport destination, never a browser API URL. The proxy preserves
the public Host header so Django's existing allowlist remains authoritative.
Using the proxy avoids mixing localhost/127.0.0.1 cookies or exposing a
Docker-internal hostname to the browser. When using Swagger directly, sign in on
that same backend hostname; its cookies may differ from the localhost application.

The initializer enables pgvector on the **first initialization of a new database
volume**. The local database owner is the configured `DB_USER`; production should
separate administrative and least-privilege application roles. Do not scale the
ingestion worker: one database-owned queue processes sources sequentially.

```powershell
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose restart
docker compose stop
docker compose up -d
```

Named volumes `curriculumai_postgres_data` and `curriculumai_private_media` preserve
records and uploaded files across restarts/recreation. Host PostgreSQL data and
`backend/media/` are separate and are not imported. Never remove volumes to fix
credentials or migrations. Changing `.env` credentials does not change an
already initialized PostgreSQL role. Rebuild images after application/dependency
changes; use `docker compose up -d --build` to recreate changed services.

## Frontend development

Use Node.js 20.19+, 22.13+, or 24+ and the committed package lock. Stop the Docker
frontend before using the same port locally; leave the backend/workers running:

```powershell
docker compose stop frontend
Set-Location frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. Vite forwards `/api/` to `http://localhost:8000`.
Only copy `frontend/.env.example` to `frontend/.env` when an override is needed.
`DEV_API_TARGET` is server-only. `VITE_API_BASE_URL` is public browser configuration;
leave it blank for the proxy. Never put provider keys, passwords or encryption keys
in `VITE_` variables. Source edits use Vite's normal hot reload without Docker rebuilds.
Stop the development server before restarting the Docker frontend:

```powershell
Set-Location ..
docker compose up -d frontend
```

React uses Django session cookies and fetches fresh CSRF before every mutation,
including after login/registration rotates CSRF. No mutation is implicitly retried.
Denied protected requests recheck identity; an unverified session hides private
workspaces. A render/module failure has a safe reload screen separate from ordinary
API errors. Conversations, passwords, verification codes and reset tokens are never
saved to localStorage/sessionStorage; only a nonsensitive startup flag is stored.

Guest chat lives in page memory and is lost on reload. Student history is encrypted
by Django and can be reopened from the sidebar. Reset links accept `uid`/`token`,
remove them from the address bar and keep them only in memory; after refresh reopen
the email link. Registration progress is also ephemeral; restart verification after
reload. The backend browser-bound grant remains the account-creation authority.

Administrators use `/admin`, `/admin/sources`, `/admin/users` and `/admin/account`.
Files are submitted individually; keep the tab open until transfer finishes.
Ingestion continues independently. Retry restarts a failed source. Delete excludes
it from new retrieval immediately and provides a server-timed two-minute undo window.
Historical citation snapshots survive source removal. Admin usage data is aggregate;
student conversations cannot be inspected through administrator APIs.

## Backend without Docker

Use Python 3.13, PostgreSQL 17 and a matching pgvector **server extension**. The
Python pgvector package alone does not install the server extension. Do not recreate
an existing database, role, `.env` or virtual environment.

```powershell
Set-Location C:\My_All_Projects\CurriculumAI
if (-not (Test-Path .venv\Scripts\python.exe)) { py -3.13 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Configure `.env` locally. Environment variables override that file. For a **new
installation only**, connect as a database administrator and provision:

```sql
CREATE ROLE curriculumai_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password curriculumai_user
CREATE DATABASE curriculumai OWNER curriculumai_user;
\connect curriculumai
CREATE EXTENSION IF NOT EXISTS vector;
```

`\password` prompts securely; never paste passwords into SQL or command arguments.
Use separate terminals for the web process and both workers:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py runserver localhost:8000
# Separate terminals in backend:
..\.venv\Scripts\python.exe manage.py process_ingestion_queue --watch
..\.venv\Scripts\python.exe manage.py process_pending_deletions --watch
```

Only INDEXED sources with usable 1536-dimensional vectors participate in retrieval.
Exact cosine search ranks the normal top-five candidates. One constrained Tier-1
call assesses whether every substantive part of the question is course-supported
and generates an answer when sufficient. A valid `supported=false` response uses
the existing labelled Tier-2 fallback. `ROUTING_MIN_SIMILARITY` is retained as legacy
diagnostic metadata; it no longer filters candidates or proves answerability.
Chunking and retrieval settings remain centrally configured. Uploaded media
is private and has no public serving route. Account creation/setup does not require
real OpenAI calls; live answer generation and embeddings do.

## Verification

```powershell
Set-Location frontend
npm test
npm run lint
npm run build
npm run test:e2e
npm run test:integration
```

Browser tests intercept application APIs using synthetic fixtures and mock AI-dependent
answers. They cover roles, auth/reset, conversation/citation flows, admin operations,
pagination/races, malformed responses, render recovery, responsive widths and axe
accessibility. Windows uses installed Edge; elsewhere install Playwright Chromium
with `npx playwright install chromium`. Live integration tests work with either the
Docker build or Vite development server; they perform anonymous reads and rejected
empty login validation only. They do not send email, create accounts or call AI.

Run backend tests on a **dedicated PostgreSQL instance**, never application tables.
Provision a test-only login/base database and `test_curriculumai_test_base`, enabling
vector in the test database. In a separate PowerShell 7 test terminal:

```powershell
Set-Location backend
$env:DB_HOST='127.0.0.1'
$env:DB_PORT='55437' # Example dedicated test-instance port; provision it first.
$env:DB_NAME='curriculumai_test_base'
$env:DB_USER='curriculumai_test_user'
$env:DB_PASSWORD=Read-Host 'Test database password' -MaskInput
..\.venv\Scripts\python.exe manage.py test --keepdb --noinput
```

`--keepdb` uses the preprovisioned test database without needing application-role
creation privileges. Close the terminal afterwards to clear its connection overrides.
The legacy `verify_models.py` wrapper requires an already migrated, separately isolated,
empty database; prefer ordinary Django discovery. Never run it on application data.

Administrator **My Account** is a read-only overview at `/admin/account`.
Email changes use `/admin/account/change-email`: confirm the current password,
then verify a code sent only to the replacement mailbox. Codes expire after ten
minutes, allow five incorrect attempts and have a sixty-second resend cooldown;
the browser-bound password proof expires after twenty minutes. No old-mailbox or
SMS proof is required. `/admin/account/change-password` uses the current password
and Django password policy without an email code. Both flows keep the same account
and preserve the current session. A real administrator password change records
`password_changed_at`; older unknown dates stay unavailable. Forgot Password
remains separate. Backend phone support is retained but absent from this UI.

System and migration consistency checks are non-destructive:

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
```

## Security and operational notes

Registered users open **My Account** from the chat sidebar (`/account`). Its
centred, read-only overview shows the current email and the last genuine password
change (unknown history stays unavailable). `/account/change-email` requires the
current password followed by a six-digit code sent only to the **new** mailbox:
ten-minute code expiry, five incorrect attempts and a sixty-second resend cooldown.
The twenty-minute password proof stays in the server session. `/account/change-password`
uses the current password and Django policy without email verification. The current
browser stays signed in; other sessions are invalidated. Forgot Password remains
email-based. The old password-code request route returns 410 and sends no mail;
legacy password-only email PATCH requests are rejected to prevent bypass. No account
or conversation is recreated by changing credentials.

Account deletion is scheduled, rather than immediate: explicit confirmation and
the current password start a two-minute undo window. `GET /api/auth/account/` returns
the server deadline; `POST /api/auth/account/undo-delete/` cancels it only before
expiry. The existing `process_pending_deletions --watch` worker now also removes
expired non-admin accounts and their owned chat history. Keep that worker supervised;
without it, permanent cleanup is delayed (the undo deadline still expires). Pending
deletion survives restarts and refreshes; email/password mutations are paused until
undo. No administrator can use these student account endpoints.

Back up the PostgreSQL/media volumes and `CHAT_ENCRYPTION_KEY` separately with
appropriate access controls. Losing the stable Fernet key makes encrypted history
unreadable. Never replace it during ordinary deployment or expose it to React.

Console email is development-only and includes verification/reset credentials.
Use real SMTP for deployment, protect mail/access logs, redact token query strings,
and keep reset pages free of third-party resources. Swagger Try it out performs real
operations and may consume AI credit; examples use synthetic values only.

Production needs HTTPS, explicit `DJANGO_ALLOWED_HOSTS`, approved CORS/CSRF origins,
secure cookies, `SECURE_SSL_REDIRECT=True`, supervised workers and a real frontend/
backend server/static-file deployment. Do not enable wildcard CORS. Trust proxy HTTPS
headers only when the proxy strips client copies and direct backend access is blocked.
Use `manage.py check --deploy` with the actual production settings. Login throttling
must use a shared cache across multiple web processes; local memory cache is for
development. Back up database/media and verify restore procedures before deployment.
