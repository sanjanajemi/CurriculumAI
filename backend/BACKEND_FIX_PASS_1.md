# Backend Fix Pass 1

This pass addresses only the QA HTTP adapter, ingestion vector eligibility,
safe account errors and environment-driven AI configuration. No Swagger,
Docker, frontend, model or migration changes are included.

## Question-answer API

`POST /api/qa/answer/` accepts JSON. Obtain a CSRF token from
`GET /api/auth/csrf/`, retain cookies and send `X-CSRFToken`, including for
guest requests. Administrators, superusers and disabled authenticated accounts
are denied normal student QA access.

Guest request:

```json
{
  "question": "Explain that more simply.",
  "guest_history": [
    {"role": "user", "content": "What is pattern matching?"},
    {"role": "assistant", "content": "It selects a case."}
  ]
}
```

Registered students first create a conversation with the existing
`POST /api/chat/conversations/` API. Then submit:

```json
{
  "question": "What is pattern matching?",
  "conversation_id": "<owned-conversation-uuid>"
}
```

Students cannot supply guest history; the service loads only their recent
owned history. Guests cannot select stored conversation/message identifiers.
The endpoint delegates directly to `qa.multiturn.answer_question()`. It does
not recreate retrieval, routing, generation or persistence logic.

Success (200) returns `answer`, `tier`, `fallback_reason`, `citations`, `label`,
`notice`, `student_message_id` and `assistant_message_id`. Tier 1 citations
contain validated markers and trusted source/location snapshots; vectors,
internal chunk IDs and filesystem paths are excluded. Tier 2 has an empty
citation list and the existing distinct insufficient-evidence,
retrieval-unavailable or empty-corpus notice. Guest message identifiers are null.

Student question/answer storage stays encrypted. If generation fails after
the student turn is saved, the error includes `student_message_id`; retry
the same question/conversation with this ID to avoid duplicate storage. An
already answered or changed turn returns 409. UI code should not blindly
retry completed requests: a repeated question without a retry ID after a
successful answer represents a new turn in the existing service.

Expected errors: invalid input 400, access/CSRF 403, foreign or absent owned
conversation 404, stale retry 409, body above 128 KiB 413, non-JSON input 415,
throttle exceeded 429, configuration/generation/infrastructure unavailable 503.
Service failures return a fixed friendly `detail`, a safe public `code`, no
answer and no citations. Missing AI generation configuration uses
`code=configuration_error`. Unexpected adapter/middleware failures return
only a fixed friendly `detail`. No raw provider/SQL/exception data is returned.

Limits are centralized in `qa/api_config.py`: guests 10 requests/minute/IP;
students 20/minute/account. These are DRF cache-based development throttles.
Use a shared cache when running multiple processes; application throttling
does not replace infrastructure rate limits. `NUM_PROXIES=0` means the current
direct-server configuration does not trust forwarded client-address headers.
Questions use the existing 8191 UTF-8 byte limit. Guest input accepts at most
100 turns inside the HTTP body limit, then the existing context service selects
its configured bounded recent window (initially 6 messages/6000 characters).

## Ingestion verification

Before `INDEXED`, every expected chunk must have nonblank searchable text,
a non-null embedding, the supported embedding model, 1536 dimensions and
`vector_norm > 0`. pgvector already rejects non-finite values. Zero vectors
can be stored in PostgreSQL but cannot be used for cosine retrieval.

Verification happens at `VECTOR_INDEXING` and again under the final source/
chunk locks at `FINAL_VERIFICATION`. Rejection produces `FAILED` with a fixed
administrator-safe stage message; the next queued source is still attempted.
No vector index or migration is required. This does not retroactively change
old source status; retrieval continues to exclude any unusable historical vectors.

## Account failure safety

The shared `AuthenticationView` preserves expected DRF validation, permission,
not-found and throttle errors. Unexpected service failures become a fixed
JSON-compatible 503 response and a static warning with no exception details.
`config.middleware.ApiFailureResponseMiddleware` also redacts unexpected
account/QA 500 responses originating outside DRF, such as session storage
failures, even with development DEBUG enabled.

Failure to update supplementary activity metadata logs a static warning and
retains an already successful response. Existing Django infrastructure logging
and deployment DEBUG settings still need production review; this pass does
not install a global logging/redaction system.

## AI configuration

Set these locally in the ignored project `.env` or process environment:

```env
OPENAI_API_KEY=
EMBEDDING_MODEL=text-embedding-3-small
OPENAI_CHAT_MODEL=
```

Supply your own actual key and chosen compatible chat model locally. Neither
is invented, printed or written by this pass. The existing `.env.example`
already has these placeholders. Embeddings remain fixed at 1536 dimensions;
blank, unsupported or malformed model/key settings produce controlled
configuration errors before SDK construction. The existing generation adapter
validates its key/chat model too. If retrieval configuration fails but external
generation is usable, preserve the existing Tier 2 retrieval-failure fallback.
If generation configuration is unavailable, return a safe 503.

## Verification and remaining review items

Regression tests cover real HTTP/session/CSRF flow, owned encrypted persistence,
guest non-persistence, citations, distinct fallback reasons, retry IDs,
throttling, unsafe errors/configuration and unusable ingestion vectors.
OpenAI SDK entry points are mocked or guarded; no live API credit is used.

Verification result: all **576 tests passed** (541 existing + 35 new) using the
normal Django discovery runner against disposable PostgreSQL on a separate
loopback port. The focused regression run passed 67 tests. Django system checks,
migration drift and installed-dependency checks passed. No migrations changed.
The real application database was not used for tests. The temporary PostgreSQL
instance was stopped and its database directory removed afterward.

Run checks from `C:\My_All_Projects\CurriculumAI\backend`:

```powershell
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
..\.venv\Scripts\python.exe -m pip check
```

Tests require separate disposable PostgreSQL databases with pgvector available.
Never point `verify_models.py` at the populated application database: it is a
legacy guarded empty-database runner, not an isolated database creator. The
normal Django runner creates `test_<DB_NAME>`; with `--keepdb`, pre-create that
database and enable pgvector using a suitably privileged test-only role.
Use a separate PostgreSQL instance for concurrency/commit tests too.

Remaining review items are outside this pass: login throttling; resolving the
registration automatic-login specification difference; deciding same-origin
proxy versus browser CORS/CSRF origins; production SMTP/HTTPS/worker startup,
encryption-key backup and reproducibility; and empirical RAG evaluation.
Frontend remains unstarted.
