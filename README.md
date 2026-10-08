# CurriculumAI

The backend is implemented through Phase 18 and Backend Fix Passes 1–2.
Swagger/OpenAPI documents all 24 REST paths (30 operations), preserving existing
session authentication and application behaviour. Docker supports local backend
execution; frontend implementation has not started. Existing Git history is unchanged.

With the Django development server running at `http://localhost:8000`, open
[Swagger UI](http://localhost:8000/api/docs/) or the
[OpenAPI schema](http://localhost:8000/api/schema/). See the
[API documentation guide](backend/docs/OPENAPI.md) for session/CSRF usage,
endpoint roles, Tier 1/Tier 2 examples and schema verification commands.
Swagger serves its assets locally; Try it out makes real API requests.

## Run the backend with Docker

Install Docker Desktop with Linux containers and Docker Compose v2. Configure the
existing ignored root `.env` using `.env.example`; do not place secrets in the
Dockerfile or Compose file. For this local HTTP setup use `DJANGO_DEBUG=True`,
`DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1` and the existing development cookie,
CORS and CSRF settings. Quote `.env` values containing `$` with single quotes
so Compose does not interpolate their contents. Do not share expanded Compose
configuration or container inspection output, which can contain credentials.

Run these commands from the repository root:

```powershell
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps -a
docker compose logs --tail=100 backend migrate ingestion-worker deletion-worker
```

Open [Swagger](http://localhost:8000/api/docs/) or the
[OpenAPI schema](http://localhost:8000/api/schema/). Backend routes use their
existing `/api/` paths; `/` is not a frontend page. Only localhost port 8000 is
published; the PostgreSQL container has no host port.

Services are PostgreSQL 17 with pgvector 0.8.6 (`db`), one-shot existing Django
migrations (`migrate`), the development server (`backend`), one ingestion worker
and one deletion worker. Django and the workers start only after the database is
healthy and migrations succeed. Compose loads the same `.env` for all Django
services and overrides only `DB_HOST=db` and `DB_PORT=5432`. The backend image runs
as a non-root user. Do not scale the ingestion worker.

The database initializer enables `vector` on the **first initialization of a new
database volume**, because the existing migrations assume it is available.
The local PostgreSQL image uses `DB_USER` as its bootstrap database owner; this
is a local academic setup, not a production database-role design. Production
should separate database administration from a least-privilege application role.

Named volumes `curriculumai_postgres_data` and `curriculumai_private_media`
preserve database and private uploaded files across container recreation. Docker
starts a separate database and media store; existing host PostgreSQL data and
`backend/media/` are neither imported nor modified. All Django services share the
media volume, which retains the image's non-root directory ownership on first use.
Uploaded documents have no public serving route. Back up both volumes and keep
the existing encryption key stable and backed up separately.

Useful commands:

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dx vector"'
docker compose exec backend python manage.py createsuperuser
docker compose restart
docker compose down
docker compose up -d --build
```

`down` stops/removes containers and the network while retaining named volumes;
never add the volume-removal flag when data must survive. Changing database
credentials in `.env` does not change an already initialized PostgreSQL role.
Apply credential rotations deliberately; do not discard a volume to solve an
authentication error. The migration service normally exits with code 0. Use
`ps -a` to see it; the other four services should remain running. Rebuild after
source or dependency changes, since source code is copied into the image rather
than bind-mounted. These commands can perform real operations; do not invoke QA
or upload live sources during infrastructure-only verification.

## Clean-machine backend setup

Use the existing GitHub backup as the source checkout. The verified environment
uses Python 3.13, PostgreSQL 17 and the pgvector server extension. Install
PostgreSQL and a pgvector server package/build matching that PostgreSQL version;
the Python `pgvector` package alone does not install the server extension.
Do not recreate an existing database, role, virtual environment or `.env`.

On a fresh checkout at `C:\My_All_Projects\CurriculumAI`:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI
if (-not (Test-Path .venv\Scripts\python.exe)) { py -3.13 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Fill the ignored `.env` locally: unique Django and Fernet keys, database password,
your OpenAI key, `EMBEDDING_MODEL=text-embedding-3-small` and a compatible chat
model. Use `DJANGO_DEBUG=True` for local HTTP. Console mail is local preview only.
No real credentials are supplied in tracked files.

Connect through `psql -U postgres -d postgres` as a database administrator.
For a **new installation only**, create the application database/role below.
`\password` prompts securely; never paste passwords into SQL or shell arguments.

```sql
CREATE ROLE curriculumai_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password curriculumai_user
CREATE DATABASE curriculumai OWNER curriculumai_user;
\connect curriculumai
CREATE EXTENSION IF NOT EXISTS vector;
SELECT extversion FROM pg_extension WHERE extname = 'vector';
```

If the extension is unavailable, install the server extension before proceeding.
Only a database administrator should enable it; the application does not require
superuser rights. Then start the backend:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py createsuperuser
..\.venv\Scripts\python.exe manage.py runserver localhost:8000
```

Keep these two commands running in **separate terminals** for continuous
ingestion and expiry cleanup; neither depends on an open browser:

```powershell
..\.venv\Scripts\python.exe manage.py process_ingestion_queue --watch
..\.venv\Scripts\python.exe manage.py process_pending_deletions --watch
```

In production, supervise/restart both workers and the web process using the
deployment platform's service manager. This project does not install a supervisor.

## Isolated test database

Use a dedicated test PostgreSQL instance where possible, especially for the
concurrency/commit tests. Never run tests or `verify_models.py` against populated
application tables. A database administrator can provision a test-only login and
empty base/test databases on that instance:

```sql
CREATE ROLE curriculumai_test_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password curriculumai_test_user
CREATE DATABASE curriculumai_test_base OWNER curriculumai_test_user;
CREATE DATABASE test_curriculumai_test_base OWNER curriculumai_test_user;
\connect test_curriculumai_test_base
CREATE EXTENSION IF NOT EXISTS vector;
```

Open a **separate test terminal** in `backend`. Set its connection variables so
they override `.env`; use your test instance's actual port, not the application
connection. The masked prompt below requires PowerShell 7.

```powershell
$env:DB_HOST='127.0.0.1'
$env:DB_PORT='55437' # Example dedicated test-instance port; provision it first.
$env:DB_NAME='curriculumai_test_base'
$env:DB_USER='curriculumai_test_user'
$env:DB_PASSWORD=Read-Host 'Test database password' -MaskInput
..\.venv\Scripts\python.exe manage.py test --keepdb --noinput
```

The runner uses `test_curriculumai_test_base`, applies migrations and keeps that
test database. Pre-enabling vector and `--keepdb` avoid granting extension or
database-creation privileges to the test login. Close this terminal afterward so
the overrides cannot accidentally affect normal startup. The legacy wrapper
requires a separately migrated, empty database; prefer normal Django discovery.

## Browser origins and production security

Development defaults allow exactly `http://localhost:5173` for both
`CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`; configure comma-separated
exact origins for other environments. No wildcard CORS is enabled. Session
credentials are allowed. Future browser clients must retain cookies, fetch
`/api/auth/csrf/` and send `X-CSRFToken` on mutations. Use `localhost` consistently
for both Vite and the backend; mixing it with `127.0.0.1` changes cookie/site rules.
Registration/login rotate CSRF, so use the token returned by those responses.
This config prepares integration without implementing a frontend.

`LOGIN_THROTTLE_RATE` defaults to `10/min` per IP. Production with multiple web
processes must configure a shared Django cache and infrastructure rate limits;
the development LocMemCache cannot coordinate budgets between processes.

Production settings are environment-driven: `DJANGO_DEBUG=False`, explicit
`DJANGO_ALLOWED_HOSTS`, exact origin lists, `SESSION_COOKIE_SECURE=True`,
`CSRF_COOKIE_SECURE=True`, `SECURE_SSL_REDIRECT=True`, SMTP and an HTTPS
`PASSWORD_RESET_CONFIRM_URL`. Blank secure-cookie/redirect overrides derive
safe defaults from DEBUG. HSTS is optional until TLS has been verified; then
set an appropriate `SECURE_HSTS_SECONDS` and decide subdomain/preload coverage.
Run `manage.py check --deploy` using the actual production configuration.

`SECURE_PROXY_SSL_HEADER=HTTP_X_FORWARDED_PROTO,https`,
`USE_X_FORWARDED_HOST` and `DRF_NUM_PROXIES` are opt-in. Enable them only behind
a trusted proxy that strips/overwrites incoming forwarded headers and blocks
direct backend access; incorrect trust can bypass HTTPS/address protections.
Direct local development defaults trust no proxy and do not force HTTPS.

Back up `CHAT_ENCRYPTION_KEY` separately and securely with tested restore
procedures. Losing it makes stored history unreadable; do not replace it during
ordinary deployment or store it alongside database backups without access controls.
Back up the database and private uploaded files too.

Reset links and verification codes are secrets. Keep reset pages/responses
uncached with no-referrer handling, avoid third-party resources on future reset
pages, and redact tokens/query strings from proxy/access logs. Console email
prints these credentials and is **development-only**. Configure real SMTP and
protect mail/server logs for deployment. No real SMTP/OpenAI calls run in tests.

Backend Fix Pass 1 adds `POST /api/qa/answer/` for guests and authenticated
students, using the existing multi-turn RAG service and encrypted persistence.
It also rejects unusable ingestion vectors and provides safe account/QA failures
and AI configuration validation. See the [API documentation guide](backend/docs/OPENAPI.md)
for the HTTP contract, CSRF, throttles and retry IDs; isolated-test instructions appear above.
Swagger and Docker usage are documented above; frontend implementation has not started.
Verification: **576 tests passed** (541 existing + 35 regression tests) on a
disposable PostgreSQL server with mocked AI calls. Django, migration drift and
dependency checks passed; no model or migration changes were needed.

Application modules, classes and methods contain practical docstrings and rationale
comments for code reading and viva preparation. API contracts and access rules are
documented in the [API documentation guide](backend/docs/OPENAPI.md).

Phase 18 adds admin-only `distinct_user_count` and `conversation_count` to knowledge
source list/detail. Counts derive from distinct registered-student owners and
conversations with Tier 1 assistant citations, without decrypting history.
Frontend implementation has NOT started.
All **541 tests passed** (512 previous + 29 Phase 18); external calls were mocked.
The wrapper's final empty-database guard exited with status 1 after detecting a
non-fixture administrator account created during verification. The account was
preserved; use a separate PostgreSQL test database for future runs. System,
migration and dependency checks passed.

Phase 17 adds administrator source deletion with a two-minute undo window,
backend permanent cleanup and preserved historical citations.
All **512 tests passed** (471 previous + 41 Phase 17);
external calls were mocked. System, migration and dependency checks passed.

Keep a separate cleanup process running alongside ingestion:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py process_pending_deletions --watch
```

Phase 16 adds bounded, owner-scoped recent history and a backend multi-turn RAG
entry point. Tier 1 history remains separate from course evidence; Tier 2 preserves
its distinct fallback reason. Student and assistant turns use encrypted storage,
while guest history stays in memory.
All **471 tests passed** (428 previous + 43 Phase 16); OpenAI calls were mocked.

Phase 15 adds external Tier 2 answers with distinct insufficient-evidence,
retrieval-failure and empty-corpus notices, encrypted persistence and friendly
complete-failure results.
All 428 tests passed, including 38 Phase 15 tests; automated OpenAI calls are mocked.
Phase 14 adds course-grounded Tier 1 generation, validated `[S#]` citations and
atomic encrypted persistence for authenticated students. Guest results stay in memory.
Phase 14 added 43 tests covering grounded generation and citation/encryption integrity.
Phase 13 Tier routing: a backend service evaluates retrieved chunks with a
provisional evidence threshold and returns Tier 1 or a distinct Tier 2 reason.
Phase 12 retrieval embeds a question and searches pgvector chunks from INDEXED
sources, returning cosine scores and citation metadata.
The Phase 11 worker connects validation, extraction, cleaning/chunking and embeddings;
only final verification marks a source INDEXED. Earlier APIs and encrypted chats
are preserved. The QA HTTP adapter was added in Backend Fix Pass 1;
frontend integration remains deferred.

## Local configuration

Run PowerShell from `C:\My_All_Projects\CurriculumAI`.
The backend reads `.env` in this project root with python-dotenv. Environment
variables already set by the caller take precedence over `.env` values.

`.env` is ignored by Git. `.env.example` contains placeholders only.
If `.env` does not exist, copy the example once:

```powershell
Copy-Item .env.example .env
```

Set these values in `.env` locally:

- `DJANGO_SECRET_KEY`: a random secret unique to this project.
- `DJANGO_DEBUG`: `True` for local development, `False` otherwise.
- `DJANGO_ALLOWED_HOSTS`: comma-separated hostnames.
- `DB_NAME`: `curriculumai`.
- `DB_USER`: `curriculumai_user`.
- `DB_PASSWORD`: the existing application database user's real password.
- `DB_HOST`: `localhost`.
- `DB_PORT`: `5432`.
- `CHAT_ENCRYPTION_KEY`: an independent backend-only Fernet key, kept stable and
  backed up securely.
- `OPENAI_API_KEY`: backend-only provider key, required only for explicit real embedding calls.
- `EMBEDDING_MODEL`: `text-embedding-3-small`, matching the fixed 1536-dimension schema.
- `RETRIEVAL_TOP_K`: initial default `5`, adjustable from 1 to 100.
- `RETRIEVAL_MAX_DISTANCE`: blank disables the optional cosine-distance filter;
  no evidence-sufficiency threshold is calibrated in Phase 12.
- `ROUTING_MIN_SIMILARITY`: provisional default `0.70`; calibrate later using real
  Scala-course questions. Restart processes after environment changes.
- `OPENAI_CHAT_MODEL`: a Responses model supporting strict JSON output, required for live generation.
- `CHAT_CONTEXT_MAX_MESSAGES`: initial default `6` recent messages.
- `CHAT_CONTEXT_MAX_CHARACTERS`: initial total history budget `6000` characters.
- `CHAT_CONTEXT_MAX_MESSAGE_CHARACTERS`: initial per-message budget `2000` characters.
- `CHAT_CONTEXT_RETRIEVAL_CHARACTERS`: up to `1000` previous student-question
  characters for ambiguous follow-up retrieval; `0` disables augmentation.

Generate a Django key without changing the virtual environment:

```powershell
.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Store that output only in your local `.env`; never commit secrets.
The backend requires nonempty database name, user, password and Django key.
It has no SQLite fallback.

## Dependencies

Dependencies are already installed in the existing `.venv`. For a reproducible
installation into this same environment when needed:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

The installed `pgvector` Python package does not install the PostgreSQL server
extension. Both are needed; the already-enabled server extension is used by Phase 10.

## Verification and startup

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py showmigrations
..\.venv\Scripts\python.exe manage.py runserver
```

Expected results: system check reports no issues; built-in and domain migrations
apply successfully and appear as `[X]`; the development server starts at
`http://127.0.0.1:8000/`. Authentication endpoints are under `/api/auth/`;
the generated Django admin route remains at `/admin/`. No accounts are created
by setup. Local HTTP session testing requires `DJANGO_DEBUG=True`.

Local development previews registration codes in
the server terminal; real inbox delivery requires your own SMTP configuration in
the ignored `.env`. No real email credentials are supplied by setup.

Configure
`PASSWORD_RESET_CONFIRM_URL` in `.env` for your trusted reset destination; local
development defaults to the backend confirmation API, and production requires HTTPS.
No Phase 5 model or migration change is needed.

The local key was generated directly in ignored `.env`.
Chat endpoints are under `/api/chat/conversations/`; guests/admins cannot use them.

Sources are registered as QUEUED without processing.
Endpoints are under `/api/knowledge/sources/`; only enabled staff can access them.
`backend/media/` is ignored by Git and has no public serving route. No Phase 7
migrations or new dependencies are required.

Extraction remains an in-memory service. The Phase 11 worker invokes it after a queued upload;
the upload request itself does not extract or change processing state.
At the Phase 8 boundary, 169 tests passed. No Phase 8 migration is needed.

The verification wrapper ran 200 tests at the Phase 9 boundary. Chunk storage is explicit; upload/extraction
does not itself write chunks or change source status. The Phase 11 worker calls
chunk storage explicitly. No Phase 9 dependency
or migration change is needed.

Embeddings are explicit calls and do not change source status. Automated tests mock OpenAI
and verify actual pgvector storage using rollback fixtures, spending no API credit.
At the Phase 10 boundary, 234 tests passed: 200 earlier tests plus 34 Phase 10 tests.
Migration 0003 introduced vector storage.

At the Phase 11 boundary, 270 tests passed: 234 earlier tests plus 36 queue tests. Start a separate worker
terminal to process future uploads while the browser is closed:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py process_ingestion_queue --watch
```

Omit `--watch` to drain the queue and exit. The worker process must stay running
for continuous ingestion. Configure the backend OpenAI key/model before live work;
the automated suite uses mocks and spends no provider credit. Admins can retry a
FAILED source with `POST /api/knowledge/sources/<uuid>/retry/` and an empty JSON body.
No Celery/Redis or OS service is required/installed by this phase.

Only INDEXED sources with usable 1536-dimensional vectors participate. Query vectors
are not saved. Exact search is used for the initial small corpus; no approximate
index, migration, new dependency or student QA endpoint is added. Automated tests mock
OpenAI and verify ranking in PostgreSQL. SUCCESS means candidates, not sufficient evidence.
At the Phase 12 boundary, 310 tests passed: 270 earlier tests plus 40 retrieval tests.

`qa.routing.route_retrieval()` routes an existing retrieval result without a new call;
`route_question()` retrieves once and then routes. The initial rule requires one
chunk with cosine similarity at least 0.70. It is a heuristic awaiting calibration.
No answer, fallback generation, citation record, HTTP endpoint or model is added.
All 347 tests passed: 310 earlier tests plus 37 Phase 13 routing tests.

The accounts, knowledge and chat apps have initial migrations; qa has no models.
The initial knowledge migration creates only the final Phase 2 chunk fields;
its already-applied correction migration remains as an empty compatibility step.
Phase 2 migrations contain no vector fields or extension operations.
Phase 10 adds embedding storage through a new migration. Citation has optional source and chunk
references that become null on deletion while citation snapshots remain.
`AUTH_USER_MODEL` is `accounts.User`, using email without a username column.
Conversation titles and message contents have binary ciphertext storage columns.
Phase 6 services encrypt titles and both message roles before persistence; use
those services for writes rather than assigning plaintext to binary columns.

System/migration checks are non-destructive. Run the legacy wrapper only on a
separately migrated test database with empty core, verification and session tables:

```powershell
..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
..\.venv\Scripts\python.exe manage.py migrate --check
..\.venv\Scripts\python.exe verify_models.py
```

## PostgreSQL and pgvector verification

In a PostgreSQL query tool connected as `curriculumai_user` to `curriculumai`, run:

```sql
SELECT current_database(), current_user;
SELECT name, default_version, installed_version
FROM pg_available_extensions WHERE name = 'vector';
SELECT extversion FROM pg_extension WHERE extname = 'vector';
SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;
```

Expected: database/user match the configuration; `vector` appears as available,
and an installed version appears when it is enabled in this database. After
migration, `django_migrations`, built-in Django tables and core application tables should exist.
An empty first extension query means the server extension is not available.
A null `installed_version` means it is available but not enabled in this database.
A suitably privileged database administrator can enable an available extension:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

Do not change other databases or install server files as part of this workspace.

## Troubleshooting

- Password authentication failed: correct the local `DB_PASSWORD` and confirm
  that `curriculumai_user` exists in the intended PostgreSQL server.
- Connection refused: confirm PostgreSQL is running at the configured host/port.
- Database does not exist: the intended `curriculumai` database must exist.
- Schema permission denied: the application role needs access to the database
  and permission to create Django tables in its schema.
- Missing required variable: populate `.env` or the process environment.

No secrets or PostgreSQL installation files are stored in tracked source.
Backend implementation is ready for full review before frontend integration.
Stop after Phase 18 verification; Phase 19 requires explicit confirmation.
