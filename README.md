# CurriculumAI

For a marker or viva preparation, start with the
[backend reading and viva guide](backend/docs/VIVA_GUIDE.md). It explains the
implemented architecture through Phase 18, security/transaction decisions, code
entry points and the limits that still need integration or evaluation. Application
modules, classes and methods now contain practical docstrings and rationale comments.
See the [documentation audit](backend/docs/DOCUMENTATION_AUDIT.md) for verification
and the file manifest. This is documentation work only; frontend work has not started.

Phase 18 adds admin-only `distinct_user_count` and `conversation_count` to knowledge
source list/detail. Counts derive from distinct registered-student owners and
conversations with Tier 1 assistant citations, without decrypting history. See
[Phase 18 notes](backend/PHASE_18_USAGE.md) for query design, privacy, deletion
semantics, files and verification. Frontend implementation has NOT started.
All **541 tests passed** (512 previous + 29 Phase 18); external calls were mocked.
The wrapper's final empty-database guard exited with status 1 after detecting a
non-fixture administrator account created during verification. The account was
preserved; use a separate PostgreSQL test database for future runs. System,
migration and dependency checks passed.

Phase 17 adds administrator source deletion with a two-minute undo window,
backend permanent cleanup and preserved historical citations. See
[Phase 17 notes](backend/PHASE_17_DELETION.md) for endpoints, failure recovery,
files and verification. All **512 tests passed** (471 previous + 41 Phase 17);
external calls were mocked. System, migration and dependency checks passed.

Keep a separate cleanup process running alongside ingestion:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py process_pending_deletions --watch
```

Phase 16 adds bounded, owner-scoped recent history and a backend multi-turn RAG
entry point. Tier 1 history remains separate from course evidence; Tier 2 preserves
its distinct fallback reason. Student and assistant turns use encrypted storage,
while guest history stays in memory. See [Phase 16 notes](backend/PHASE_16_MULTITURN.md)
for service use, context limits, retry behaviour, changes, tests and limitations.
All **471 tests passed** (428 previous + 43 Phase 16); OpenAI calls were mocked.

Phase 15 adds external Tier 2 answers with distinct insufficient-evidence,
retrieval-failure and empty-corpus notices, encrypted persistence and friendly
complete-failure results. See [Phase 15 fallback notes](backend/PHASE_15_FALLBACK.md)
for service use, configuration, file changes, verification and limitations.
All 428 tests passed, including 38 Phase 15 tests; automated OpenAI calls are mocked.
Phase 14 adds course-grounded Tier 1 generation, validated `[S#]` citations and
atomic encrypted persistence for authenticated students. Guest results stay in memory.
See [Phase 14 generation notes](backend/PHASE_14_GENERATION.md) for configuration,
the service contract, security boundaries, verification and known limitations.
Phase 14 added 43 tests covering grounded generation and citation/encryption integrity.
Phase 13 Tier routing: a backend service evaluates retrieved chunks with a
provisional evidence threshold and returns Tier 1 or a distinct Tier 2 reason.
Phase 12 retrieval embeds a question and searches pgvector chunks from INDEXED
sources, returning cosine scores and citation metadata.
The Phase 11 worker connects validation, extraction, cleaning/chunking and embeddings;
only final verification marks a source INDEXED. Earlier APIs and encrypted chats
are preserved. QA HTTP endpoints and frontend integration remain deferred.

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
  backed up securely. See the Phase 6 notes for generation without displaying it.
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

See [Phase 3 authentication notes](backend/PHASE_3_AUTH.md) for endpoint contracts,
CSRF/session handling, roles, ownership, activity tracking, tests and a complete
PowerShell login/logout example.

See [Phase 4 registration notes](backend/PHASE_4_REGISTRATION.md) for registration
contracts, safeguards, the new verification migration, SMTP configuration and a
complete PowerShell registration example. Local development previews codes in
the server terminal; real inbox delivery requires your own SMTP configuration in
the ignored `.env`. No real email credentials are supplied by setup.

See [Phase 5 account notes](backend/PHASE_5_ACCOUNTS.md) for reset/deletion/admin
contracts, privacy rules, 72-test verification and manual API checks. Configure
`PASSWORD_RESET_CONFIRM_URL` in `.env` for your trusted reset destination; local
development defaults to the backend confirmation API, and production requires HTTPS.
No Phase 5 model or migration change is needed.

See [Phase 6 chat notes](backend/PHASE_6_CHAT.md) for encryption/key setup, chat
API contracts, the manual-title migration, 107-test verification and complete
PowerShell/SQL checks. The local key was generated directly in ignored `.env`.
Chat endpoints are under `/api/chat/conversations/`; guests/admins cannot use them.

See [Phase 7 source notes](backend/PHASE_7_SOURCES.md) for supported files/URLs,
one-file multipart requests, the 100 MB limit, private media, 137-test verification,
and PowerShell/API checks. Sources are registered as QUEUED without processing.
Endpoints are under `/api/knowledge/sources/`; only enabled staff can access them.
`backend/media/` is ignored by Git and has no public serving route. No Phase 7
migrations or new dependencies are required.

See [Phase 8 extractor notes](backend/PHASE_8_EXTRACTORS.md) for the common extraction
contract, page/slide/document metadata, controlled failures, website DNS/IP/redirect
and TLS safeguards, extraction dependencies, limits and manual inspection. Extraction
remains an in-memory service. The Phase 11 worker invokes it after a queued upload;
the upload request itself does not extract or change processing state.
At the Phase 8 boundary, 169 tests passed. No Phase 8 migration is needed.

See [Phase 9 chunk notes](backend/PHASE_9_CHUNKS.md) for cleaning/code preservation,
the initial 1200-character size/200-character overlap, metadata and transactional
replacement behaviour, manual chunk inspection and tuning limitations. The current
verification wrapper ran 200 tests at the Phase 9 boundary. Chunk storage is explicit; upload/extraction
does not itself write chunks or change source status. The Phase 11 worker calls
chunk storage explicitly. No Phase 9 dependency
or migration change is needed.

See [Phase 10 embedding notes](backend/PHASE_10_EMBEDDINGS.md) for the provider
contract, batched requests, strict vector validation, re-embedding safeguards,
environment setup, new migration, tests and SQL/manual verification. Embeddings
are explicit calls and do not change source status. Automated tests mock OpenAI
and verify actual pgvector storage using rollback fixtures, spending no API credit.
At the Phase 10 boundary, 234 tests passed: 200 earlier tests plus 34 Phase 10 tests.
Migration 0003 introduced vector storage.

See [Phase 11 ingestion notes](backend/PHASE_11_INGESTION.md) for queue ownership,
exact stage tracking, failure/recovery/retry, the new migration and manual checks.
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

See [Phase 12 retrieval notes](backend/PHASE_12_RETRIEVAL.md) for the backend service,
structured outcomes, exact cosine search, metadata, settings, tests and shell inspection.
Only INDEXED sources with usable 1536-dimensional vectors participate. Query vectors
are not saved. Exact search is used for the initial small corpus; no approximate
index, migration, new dependency or student QA endpoint is added. Automated tests mock
OpenAI and verify ranking in PostgreSQL. SUCCESS means candidates, not sufficient evidence.
At the Phase 12 boundary, 310 tests passed: 270 earlier tests plus 40 retrieval tests.

See [Phase 13 routing notes](backend/PHASE_13_ROUTING.md) for evidence assessment,
four distinct outcomes/reasons, provisional threshold, diagnostics and manual checks.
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

See [Phase 2 schema notes](backend/PHASE_2_SCHEMA.md) for relationships, deletion
semantics, the existing database transition, SQL inspection, and model checks.
Run these checks while core, verification and session tables are empty:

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
