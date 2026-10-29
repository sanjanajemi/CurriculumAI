# CurriculumAI API documentation

The OpenAPI 3 schema describes the implemented backend through Phase 18 and
Backend Fix Passes 1–2 and subsequent account/security changes. Session
authentication and permissions remain unchanged. Reset-link validation now uses
a CSRF-protected POST body. See the root README for full-stack setup.

## Open locally

Install the pinned backend requirements, configure the ignored root `.env` as
described in the root README, then run:

```powershell
Set-Location C:\My_All_Projects\CurriculumAI\backend
..\.venv\Scripts\python.exe manage.py runserver localhost:8000
```

- Swagger UI: <http://localhost:8000/api/docs/>
- OpenAPI schema: <http://localhost:8000/api/schema/>
- JSON schema: <http://localhost:8000/api/schema/?format=json>

Swagger's JavaScript, stylesheet and favicon are supplied by the pinned
`drf-spectacular-sidecar` package, rather than a remote CDN. Django's development
server serves these static assets when DEBUG is enabled. A future deployment
must run `collectstatic` and serve `STATIC_ROOT` through its static-file server;
this task does not add a deployment or expose private uploaded media.

The documentation pages are deliberately public, like the public API surface.
They contain schema metadata and synthetic examples, never application records.
Access to real endpoints still follows their existing permissions. A deployment
may restrict documentation URLs through its access gateway if desired.

## Session and CSRF workflow

There is no JWT or student username. Login accepts email and password. Django
sets an HttpOnly session cookie, and CSRF protects browser mutations.

1. Open Swagger on the **same origin as Django**. Use login with your own account,
   or finish request-code → verify-code → complete-registration in the same
   browser. Registration completion automatically authenticates the student.
2. Leave the `X-CSRFToken` placeholder at `AUTO`. Swagger obtains a fresh token
   from `/api/auth/csrf/` before every POST, PATCH or DELETE and replaces it.
   This also handles token rotation after login and registration.
3. The browser sends its cookies; do not paste a cookie into the Swagger
   Authorize dialog. Browsers do not permit Swagger JavaScript to set Cookie.
4. Use logout when finished. Swagger does not persist authorization data.

Other clients must retain cookies, first obtain `csrfToken` through the CSRF
endpoint and send it in `X-CSRFToken` on mutations. Retain the replacement token
returned after login/registration. CORS/CSRF trusted origins for future browser
clients remain configured through the existing environment settings.

**Try it out makes real requests.** It can send email, change passwords,
upload/delete sources, persist encrypted messages or spend OpenAI credit.
Examples use fictitious identifiers, mailbox addresses and placeholders;
replace inputs locally. Never publish real passwords, codes, reset tokens or
session cookies in documentation or screenshots.

## Endpoint coverage and access

The schema covers **24 REST paths / 30 operations**, excluding the documentation
pages themselves and Django's separate administration site. GET means read;
POST/PATCH/DELETE retain the existing mutation and validation semantics.

| Path | Methods | Access / purpose |
| --- | --- | --- |
| `/api/auth/csrf/` | GET | Public CSRF bootstrap |
| `/api/auth/login/` | POST | Public email/password session login |
| `/api/auth/logout/` | POST | Authenticated account; end session |
| `/api/auth/me/` | GET | Authenticated safe identity |
| `/api/auth/register/request-code/` | POST | Public email verification request |
| `/api/auth/register/verify-code/` | POST | Public code verification, browser-bound grant |
| `/api/auth/register/complete/` | POST | Public verified account creation and automatic login |
| `/api/auth/password-reset/request/` | POST | Public generic reset acknowledgement |
| `/api/auth/password-reset/validate/` | POST | Public CSRF-protected validation; uid/token in JSON body |
| `/api/auth/password-reset/confirm/` | POST | Public CSRF-protected new password; credentials in JSON body |
| `/api/auth/account/` | DELETE | Student's own account, confirmation and password |
| `/api/auth/admin/profile/` | GET, PATCH | Administrator's own profile |
| `/api/auth/admin/password/` | POST | Administrator password change |
| `/api/auth/admin/users/` | GET | Administrator; safe email/activity labels only |
| `/api/chat/conversations/` | GET, POST | Student; own collection / create conversation |
| `/api/chat/conversations/{conversation_id}/` | GET, PATCH, DELETE | Student owner; detail / rename / delete |
| `/api/chat/conversations/{conversation_id}/messages/` | GET, POST | Student owner; history / store student message |
| `/api/qa/answer/` | POST | Guest or student; existing multi-turn RAG service |
| `/api/knowledge/sources/upload/` | POST | Administrator; one PDF, PPTX or DOCX, max 200 MB (209715200 bytes, inclusive) |
| `/api/knowledge/sources/website/` | POST | Administrator; register a public HTTP/HTTPS URL |
| `/api/knowledge/sources/` | GET | Administrator; source list and aggregate usage |
| `/api/knowledge/sources/{source_id}/` | GET | Administrator; detail and aggregate usage |
| `/api/knowledge/sources/{source_id}/retry/` | POST | Administrator; requeue FAILED source |
| `/api/knowledge/sources/{source_id}/delete/` | POST | Administrator; start two-minute deletion grace period |
| `/api/knowledge/sources/{source_id}/undo-delete/` | POST | Administrator; cancel before deadline |

Staff/superusers cannot use student QA or inspect student history. Guests do not
select stored conversations. Foreign and absent conversation IDs both return
404. Collections use existing 50-row page-number pagination (`count`, `next`,
`previous`, `results`). The OpenAPI `x-access-role` extension and descriptions
state the role boundary; the cookie security scheme alone cannot express roles.

Account update/password change endpoints currently belong to administrators.
Students use the existing password-reset flow. No new account routes were added
just to satisfy documentation headings.

## QA contracts and failure meaning

Guests send `question` and optional `guest_history` with user/assistant roles;
their result/history is not stored. Students must send an owned
`conversation_id`; stored history is selected by the backend. An optional
`student_message_id` retries a matching unanswered turn without duplication.

- **TIER_1:** grounded in retrieved INDEXED course chunks, validated `[S1]`
  citations and source/location snapshots; `fallback_reason` is null.
- **TIER_2:** external general answer, an explicit label/notice and no course
  citations. `INSUFFICIENT_EVIDENCE` means retrieval succeeded but lacked adequate
  evidence; `RETRIEVAL_FAILURE` means retrieval was unavailable;
  `EMPTY_CORPUS` means no usable indexed material existed.
- **Complete failure:** no answer is invented. A safe 503 response has a friendly
  detail, optionally the existing structured failure envelope. A stale student
  turn returns 409. Provider errors, ciphertext and configuration secrets are
  never documented as response fields.

The 200 schema uses a discriminated Tier 1/Tier 2 union. Examples show all three
fallback reasons. Message IDs are null for guests. History responses contain
authorized decrypted text, while PostgreSQL persistence remains encrypted.
Prior assistant text helps interpret context but never becomes course evidence.

## Source lifecycle and privacy

Uploads use a binary multipart file picker, not an example storage path. Source
registration returns QUEUED; ingestion runs outside the request in the existing
worker. Failed-source retry and deletion actions use an empty JSON object `{}`.
Only INDEXED sources participate in retrieval. PENDING_DELETION immediately
excludes a source, allows undo for two minutes and is later cleaned up by the
existing worker. Historical citation snapshots survive permanent deletion.

The source list/detail exposes `distinct_user_count` and `conversation_count`.
These are distinct aggregate counts of Tier 1 assistant citations, not per-user
analytics. No user identities, conversation IDs, content, exact activity times,
vectors or filesystem paths are included.

Existing errors remain unchanged: 400 validation errors can be field maps,
non-field lists or a detail envelope; 401 is generic failed login, 403 covers
permissions/CSRF, 404 missing resources, 409 state conflicts, 413 size limits,
415 unsupported content types, 429 throttling, and 503 safe service failures.
Documented responses reflect those different contracts rather than imposing a
new universal error format. Method-not-allowed and infrastructure/proxy failures
are standard HTTP concerns outside endpoint-specific examples.

## Verification and maintenance

```powershell
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py spectacular --file media/openapi-schema.yaml --validate --fail-on-warn
..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
..\.venv\Scripts\python.exe manage.py test config.test_openapi --noinput
```

Use the README's isolated PostgreSQL test-database procedure for the **full**
`manage.py test` suite. Never point destructive test helpers at application data.
Documentation tests use SimpleTestCase, which forbids database access, and mock
provider constructors/email during generation. They check coverage against live
URL registrations, schema validation, cookie/CSRF, pagination, response privacy,
password write-only widgets, Tier unions and locally served Swagger HTML.

Implementation locations:

- `config/openapi_settings.py`: title, role/session explanation, local assets and
  fresh-CSRF same-origin Swagger transport.
- `config/schema.py`: shared response contracts and documentation-only schema
  finalization for password widgets, null-only fields and valid blank states.
- Each app's `api_schema.py`: annotations, existing serializer references and
  response-only contracts for hand-built dictionaries.
- Existing views: `extend_schema_view` annotations; their methods stay unchanged.
- `config/test_openapi.py`: documentation regression tests.

Verification for this documentation pass: **614 backend tests passed** on an
isolated PostgreSQL 17 cluster (602 existing plus 12 documentation tests), with
pgvector enabled and external calls mocked. Django check, migration drift,
dependency check and schema validation with `--fail-on-warn` passed. A headless
Edge preview rendered all 30 operations; the Swagger page, schema and local
assets responded successfully. No application database was reset or migrated.

Keep annotations synchronized when a future authorized API change is made. The
schema communicates ownership and conditional requirements in prose where
OpenAPI cannot enforce caller-dependent validation. Generated examples cannot
guarantee model correctness, provider availability or a particular live answer.

Library references: [drf-spectacular customization](https://drf-spectacular.readthedocs.io/en/latest/customization.html)
and [settings](https://drf-spectacular.readthedocs.io/en/stable/settings.html).
