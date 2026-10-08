# CurriculumAI backend: reading guide and viva notes

This guide describes the **implemented backend through Phase 18**, not the complete
future product. Read `PRODUCT.md` for requirements and `CODEX_IMPLEMENTATION_PLAN.md`
for the phase boundaries. The existing `PHASE_*.md` files record historical increments;
their statements about deferred functionality refer to their own phase.

This documentation audit changes docstrings/comments only. It does not add features,
change algorithms, edit migration files, alter API paths or start the frontend.

## A two-minute explanation

CurriculumAI answers conceptual Scala questions using a shared corpus of approved
course material. An administrator registers one file or website per request. A
standalone worker extracts raw text, cleans it conservatively, makes overlapping
chunks, preserves location metadata and generates embeddings. PostgreSQL stores
the relational data and pgvector stores the 1536-dimensional chunk vectors.

For a question, the backend embeds the question and searches only usable chunks
from successfully indexed sources. A provisional similarity rule decides whether
there is enough candidate evidence for Tier 1. Tier 1 sends retrieved course text
to OpenAI with grounding instructions, validates citations, and rechecks that the
source material has not changed. Tier 2 uses general model knowledge, clearly labels
the answer as external, preserves the reason for fallback and has no course citations.

Authenticated students have owner-only encrypted chat history. Guests have no
permanent chat history. Administrators manage sources and see aggregate usage,
but the application does not give them access to student conversation contents.

## Architecture and where to read first

| Layer | Responsibility | Start reading |
| --- | --- | --- |
| Project configuration | Environment, PostgreSQL, session/CSRF, private media | `config/settings.py`, `config/urls.py` |
| Accounts | Email-only identity, verified registration, recovery, role permissions | `accounts/models.py`, `registration.py`, `recovery.py`, `permissions.py` |
| HTTP boundary | Parse/validate inputs, enforce roles, translate safe failures | Each app's `urls.py`, `views.py`, `serializers.py`; `accounts/account_views.py` |
| Chat persistence | Ownership, encrypted content, ordering and titles | `chat/selectors.py`, `encryption.py`, `services.py`, `models.py` |
| Source preparation | Validation, extraction, cleaning/chunking, embeddings | `knowledge/validation.py`, `extraction/`, `chunking.py`, `embeddings/` |
| Background work | Sequential queue, committed stages, expiry cleanup | `knowledge/ingestion.py`, `ingestion_lock.py`, `deletion.py`, management commands |
| Retrieval and routing | Exact cosine search, provisional evidence assessment | `qa/retrieval.py`, `routing.py`, their configuration modules |
| Generation | Grounding, external fallback, output validation, atomic persistence | `qa/generation/`, `qa/fallback/`, `answers.py` |
| Multi-turn orchestration | Bounded recent context and one user/assistant turn | `qa/context.py`, `multiturn.py` |
| Usage statistics | Distinct student/conversation aggregates with no decryption | `knowledge/usage.py` |

Views are thin adapters; explicit services own the workflows. Provider adapters
contain SDK details, while business services independently validate provider output.
This makes external calls mockable and prevents the rest of the system from depending
on one SDK response shape. Immutable dataclass results make service boundaries visible.

```mermaid
flowchart LR
    A[Administrator source API] --> B[(Queued source in PostgreSQL)]
    B --> C[Sequential ingestion worker]
    C --> D[Extraction and cleaning]
    D --> E[Chunks and location metadata]
    E --> F[OpenAI embeddings]
    F --> G[(Verified INDEXED chunks and vectors)]
    Q[Current question and bounded context] --> R[Query embedding and cosine retrieval]
    G --> R
    R --> T[Explicit tier routing]
    T --> U[Tier 1 grounded generation and citations]
    T --> V[Tier 2 external answer with reason]
    U --> W[Owner-only encrypted persistence or guest memory]
    V --> W
```

## Data relationships and deletion

| Model | Why it exists | Important integrity rule |
| --- | --- | --- |
| `accounts.User` | Django account whose login identity is email | Case-insensitive email uniqueness; no username field |
| `PendingEmailVerification` | Registration challenge before account creation | Hashed code, expiry, attempts, resend timing and verified timestamp |
| `KnowledgeSource` | One registered private file or website | Input matches source type; lifecycle gates retrieval |
| `DocumentChunk` | Ordered source text and optional vector | Unique `(source, chunk_index)`; fixed vector dimension/model contract |
| `Conversation` | One student's saved chat | Required owner; encrypted title; manual rename flag |
| `Message` | Ordered student/assistant turn | Unique sequence per conversation; encrypted content; constrained tier/reason |
| `Citation` | Generation-time reference to actual course evidence | Message-owned, optional source/chunk links, independent snapshots |

```mermaid
erDiagram
    USER ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ MESSAGE : contains
    MESSAGE ||--o{ CITATION : cites
    KNOWLEDGE_SOURCE ||--o{ DOCUMENT_CHUNK : owns
    KNOWLEDGE_SOURCE o|--o{ CITATION : optional_live_source
    DOCUMENT_CHUNK o|--o{ CITATION : optional_live_chunk
```

Account deletion cascades through the student's conversations, messages and
citations. Source deletion cascades through chunks/vectors, but the citation source
and chunk links use `SET_NULL`. Historical answer text and citation snapshots remain.
Deleting a database `FileField` row does not itself remove the stored file: the
deletion service explicitly coordinates storage cleanup.

Migration files are historical schema operations and are deliberately untouched
by this audit. Migration helpers use historical models rather than importing the
current model definitions. See `PHASE_2_SCHEMA.md` for the earlier custom-user
transition and compatibility checkpoint; do not reconstruct that transition by
editing migration history or resetting a populated database.

## Authentication, registration and permissions

`AUTH_USER_MODEL = 'accounts.User'` and `USERNAME_FIELD = 'email'` configure Django's
identity protocol; the latter setting's name does not imply a username column.
The manager trims and lowercases email, while a SQL expression uniqueness constraint
guards concurrent/bulk writes. This is a deliberate project identity policy.

Passwords use Django's salted one-way password hashing. They are not encrypted or
recoverable. Login verifies a password against its hash; reset replaces the hash.

Registration runs in three stages:

1. Request a cryptographically random six-digit code; store only its Django hash.
2. Verify the unexpired code and consume it. Retain a challenge-bound grant in the
   server-managed session, rotating the session key.
3. Submit matching policy-valid passwords and consume that grant/challenge while
   atomically creating the user. **Backend Fix Pass 2 now establishes a Django
   session immediately**, rotates session/CSRF credentials, and returns a fresh
   CSRF token plus safe student identity. No second manual login is required.

The code expires after ten minutes, resending has a sixty-second cooldown, and
five incorrect attempts exhaust the code. The verified completion grant has its
own ten-minute window. Incorrect-attempt updates commit before rejection, because
raising inside the transaction would undo the security counter.

Session cookies authenticate the browser. CSRF protection is a separate requirement
for browser mutations, including anonymous login/registration/reset. The browser
obtains a token from the CSRF endpoint, sends the token header and retains session
cookies. Login rotates CSRF/session state. HttpOnly/SameSite and production Secure
cookies reduce exposure; these are not substitutes for HTTPS or server permissions.

Enabled staff enter administrator APIs. Enabled non-staff/non-superusers enter
student history APIs. Administrator privileges do not imply student chat access.
Permission checks appear in views and are repeated under account locks for sensitive
service writes. An unguessable UUID is an identifier, not authorization.

Password recovery uses Django's established token generator and password forms.
Receipts/cooldowns are generic for unknown and ineligible accounts. Reset destinations
come from trusted configuration, not a request Host header. Account deletion requires
affirmative confirmation and the current password. Administrator self-deletion is
not offered. Activity labels use an internal ninety-day interval; `is_active` instead
means the account is enabled. Administrators receive labels, not exact activity times.

## Encryption and privacy

Read `chat/encryption.py` together with `chat/selectors.py`: cryptography and
authorization solve different problems.

- Fernet provides randomized authenticated encryption for stored titles and messages.
- `CHAT_ENCRYPTION_KEY` stays in backend environment configuration, separately from
  PostgreSQL and Django's `SECRET_KEY`. A database-only disclosure therefore does
  not also provide the configured decryption key.
- The authenticated payload includes a version and expected owner/record/field
  context. A copied valid ciphertext is rejected when its record context differs.
  This context is inside the payload, not a separate Fernet associated-data API.
- Owner-scoped queries run before decryption. Plaintext history is used temporarily
  in backend memory and is not logged or stored in a plaintext message column.
- Context dataclasses exclude message content from their representation to reduce
  accidental logging exposure. This does not make all Python memory inaccessible.

Encryption at rest does not prevent a compromised running backend/key holder from
decrypting content. It does not hide all metadata: IDs, roles, tier, timestamps and
citation snapshots remain relational fields. Selected question/context/evidence text
is intentionally submitted to the configured AI provider for generation. `store=False`
requests no Responses application state; it is not a universal guarantee about the
provider's retention policies. Key rotation/recovery and production hardening require
separate operational planning. Losing the key makes saved content unreadable.

## Ingestion: reasoning behind each stage

| Stage | What it establishes | Why it matters |
| --- | --- | --- |
| `FILE_VALIDATION` | Persisted URL/file/type still passes validation | Registration-time checks alone cannot prove later input is unchanged |
| `FILE_STORAGE` | Registered file is readable and nonempty | Missing storage becomes a controlled failure |
| `TEXT_EXTRACTION` | Raw ordered segments and locations | Source formats disappear behind one contract; no invented OCR text |
| `CLEANING` | Conservative deterministic spacing/control cleanup | No LLM rewrites source wording; code syntax/indentation remain useful |
| `CHUNKING` | Bounded overlapping windows | Retrieval needs focused passages; overlap retains boundary context |
| `METADATA_ATTACHMENT` | Atomically stored chunks with source locations | Later citations must be traceable to the course source |
| `EMBEDDING_GENERATION` | Validated vectors in matching text order | Wrong dimensions/order/nonfinite values cannot be silently stored |
| `VECTOR_INDEXING` | Stored vector model/dimension/count checks | This name means vector-storage verification, not creating an approximate index |
| `FINAL_VERIFICATION` | Text/location/vector state matches the current attempt | Only complete, unchanged source preparation becomes `INDEXED` |

The PDF extractor preserves one-based pages and does not implement OCR. The PPTX
extractor reads text frames, nested groups and tables with one-based slides. DOCX
preserves paragraph/table order, heading context and useful block locators, avoiding
duplicate merged cells. Websites return one fetched page, not a recursive crawler
or JavaScript browser. Empty/corrupt/encrypted/oversized input produces safe errors.

Upload checks cover supported extensions, format signature/package structure,
safe basename handling and actual received byte limits. They are not antivirus
scanning or proof that every document is benign. The initial file cap is
`100 * 1024 * 1024` bytes. UUID storage names avoid trusting user paths. Uploaded
media is private; `MEDIA_URL` does not create a publicly served media route.

Website SSRF protection validates HTTP(S) structure, ports and hostnames, resolves
every DNS answer, rejects nonpublic/transition addresses and pins the connection
to an already validated IP. Each redirect is validated; HTTPS downgrade is rejected.
The original hostname remains in Host/TLS checks, so pinning does not disable
certificate verification. Response sizes, redirect count and socket waits are bounded;
compressed bodies are refused. No environment proxy, cookie jar, automatic redirects
or extra resource fetching is used. The elapsed deadline is checked between operations;
it does not forcibly cancel a blocking DNS lookup or every in-progress socket operation.

Cleaning preserves likely code, quoted strings, inline code and ambiguous indentation
rather than risking damage to Scala syntax. Chunking uses characters, not tokens,
with initial maximum size **1200** and overlap **200**. Natural boundaries can shorten
windows. Consecutive segments share a group only when page, slide and section agree;
overlap stays within that group. Metadata preserves contributing segment locations
and cleaned-text offsets, not original-file byte positions. Configuration is provisional.

Embeddings use **`text-embedding-3-small`, 1536 dimensions**, with provider batches
of 32. Returned vectors are checked for count, ordering, numeric type, dimension,
finiteness and float32 representation. Provider calls occur before write locks.
Atomic persistence rechecks the source attempt/state and chunk text so stale results
cannot replace current embeddings. Failure leaves old valid vectors intact.

## Queue, transactions and concurrent changes

The queue is PostgreSQL source state, not browser memory. The worker claims the
oldest queued source by upload time/UUID and processes one at a time. A PostgreSQL
**session advisory lock** spans short stage transactions; a row lock alone would
end at each commit and could allow another worker between stages. A partial SQL
uniqueness constraint is an additional guard against two `PROCESSING` rows.

Ownership is tied to the physical PostgreSQL session. Reconnection does not restore
the lock. The worker checks ownership around embedding calls. Each attempt also has
a UUID; delete/undo/retry cannot revive writes from an old attempt. With exclusive
queue ownership, a restarted worker can classify abandoned processing as failed.
Source/domain failures do not stop later queue entries; infrastructure/lock failures
stop unsafe continuation. FIFO means claim order, not simultaneous throughput.

Chat writes lock account then conversation to serialize message ordering and align
with account-deletion lock order. Tier 1 final persistence then locks sources/chunks
in deterministic order. Network calls hold no row locks; freshness checks after
those calls prevent attaching an answer to a changed question or deleted source.
The assistant message and all its citations commit together. Failed generation may
leave an unanswered encrypted student message, which can be retried using its ID.

## Retrieval, routing, generation and follow-ups

Only usable chunks belonging to `INDEXED` sources are searchable. Missing vectors,
wrong model/dimension, zero-norm vectors and blank text are excluded. Eligibility
is checked again after question embedding because deletion may occur during the wait.
Query embeddings are transient and are not permanently written to PostgreSQL.

Search uses exact pgvector cosine distance:

```text
distance = 1 - dot(a, b) / (norm(a) * norm(b))
similarity = 1 - distance
```

Lower distance is better; similarity is mathematically in `[-1, 1]`. The default
top-k is **5**, with stable tie-breaks. There is no approximate HNSW/IVFFlat index;
the current design favours a simple exact baseline before corpus-scale measurements.
An optional candidate distance cutoff is separate from evidence routing.

The initial routing rule accepts at least one validated candidate with similarity
at or above **0.70** and passes qualifying chunks to Tier 1. This is a provisional
relevance heuristic, not a calibrated confidence score or proof of factual support.
Empty usable corpus, weak evidence and technical failure remain distinct outcomes.

Tier 1 supplies only retrieved course chunks as evidence. Conversation history is
marked as untrusted reference context. The model must acknowledge unsupported claims.
The backend validates structured JSON, nonblank bounded answer text, exact allowed
`[S1]`-style markers, matching inline/citation sets and nonempty verbatim quotes.
Citation metadata comes from current backend records, not model-invented titles,
URLs or page numbers. Evidence freshness is rechecked before persistence.

These checks establish traceability and reject malformed/unknown citations. They
cannot prove semantic entailment or guarantee an LLM never draws on its training
knowledge. Grounding quality still requires representative evaluation.

Tier 2 uses general model knowledge without course evidence or browsing tools. Its
fixed backend notice says whether retrieval was unavailable, evidence insufficient
or no indexed corpus usable. It rejects citation-like output markers and stores no
course citations. A technical/provider/storage failure does not fabricate an answer
or expose stack traces. Only explicit Tier 1 `INSUFFICIENT_SUPPORT` is rerouted to
insufficient-evidence Tier 2; other Tier 1 failures are not relabelled retrieval failure.

Recent context defaults to **6 messages**, **6000 total characters**, **2000 per
message**, with up to **1000 student-context characters** for retrieval augmentation.
Only selected owner history is decrypted, and budgets stop further decryption.
For ambiguous English follow-ups, a conservative heuristic appends bounded prior
student questions while keeping the current question first/verbatim. Prior assistant
claims never enter that retrieval augmentation and never become course evidence.
Guests supply bounded in-memory history. These character limits are not token counts.

## Source deletion and usage statistics

Delete immediately changes status to `PENDING_DELETION` and sets a fixed two-minute
deadline; new retrieval stops using the source. Repeated requests cannot extend it.
Undo is permitted strictly before expiry. Indexed sources keep their existing vectors;
interrupted processing requeues a full restart with the old attempt invalidated.

An independent cleanup process uses bounded keyset batches and row locks with
`skip_locked`. It rechecks expiry under the lock. File/database operations do not
share a distributed transaction: storage failure rolls back staged row deletion;
a later commit/crash failure after file removal leaves persistent retry state.
Missing local files are harmless on retry. Namespace, resolved-path and shared-file
checks prevent deleting unrelated files. Physical cleanup may lag expiry due to
polling, locks or failures; pending sources remain excluded throughout.

Usage follows `KnowledgeSource → Citation → Message → Conversation → User` using
filtered `COUNT(DISTINCT ...)`. Only Tier 1 assistant citations linked to a live
source count. Repeated citations do not inflate user or conversation totals. Inactive
registered students count; staff/superusers are excluded by their current role flags.
No chat hydration/decryption, user lists or conversation IDs are returned. Counts
reflect retained history, not lifetime analytics; account/chat deletion can reduce
them. Source deletion removes that source from current reports while historical
citation snapshots remain untouched.

## Viva questions to rehearse

| Question | Short answer and code to point at |
| --- | --- |
| Why RAG instead of only a language model? | Retrieved approved course passages provide explicit evidence and traceable references; `qa/retrieval.py`, `qa/generation/prompts.py`. Grounding still needs evaluation. |
| Why separate services and views? | HTTP validation/permissions stay readable; parsing, provider calls and persistence can be tested independently with injected mocks. |
| Why hash passwords but encrypt messages? | Passwords need comparison, not recovery. Chat history must later be read by its owner; `accounts/models.py`, `chat/encryption.py`. |
| Does encryption itself enforce ownership? | No. Owner-scoped queries must run before decryption; `chat/selectors.py`, `chat/services.py`. |
| Why an advisory lock? | It remains held across committed stage transactions and browser-independent work; `knowledge/ingestion_lock.py`. |
| Why validate again after a network call? | A question, source, chunk, role or attempt may change while waiting; freshness checks prevent stale writes/answers. |
| Why overlap chunks? | Preserve context near passage boundaries while keeping retrieval focused; `knowledge/chunking.py`. It trades duplicate context for continuity. |
| Why preserve metadata? | A relevant vector alone cannot identify a page/slide/section for a citation; metadata carries provenance through the pipeline. |
| Is 0.70 a scientifically proven threshold? | No. It is a documented initial heuristic for later calibration, not a probability; `qa/routing_config.py`. |
| Does a valid citation prove the claim is correct? | No. Marker/quote checks establish provenance, not semantic entailment; `qa/generation/prompts.py`. |
| Why distinguish weak evidence from retrieval failure? | A failed search cannot honestly establish insufficient evidence; fixed Tier 2 notices preserve the difference. |
| Why no citations for Tier 2? | No course evidence supports that external answer; citations would misleadingly imply course grounding. |
| Why not send the entire conversation? | Bound cost, exposure and prompt size; decrypt only necessary owner history; `qa/context.py`. |
| Why snapshots with nullable citation links? | Source deletion must not destroy understandable historical answers; `chat/models.py`. |
| Are storage and SQL deletion perfectly atomic? | No. The service uses durable retry state/idempotent storage deletion to recover across that boundary; `knowledge/deletion.py`. |
| Can an administrator read chats to count usage? | No. SQL aggregate IDs are used internally; only distinct counts leave the source API; `knowledge/usage.py`. |

## Implemented API boundary and remaining integration work

Existing HTTP APIs cover session authentication, verified registration, password
reset, account management, owner chat storage/history and administrator knowledge
source management/usage. Exact paths are in `config/urls.py` and app URL modules.

**Backend Fix Pass 1 adds `POST /api/qa/answer/`.** It validates guest/student
input, requires CSRF, checks owned student conversations and applies separate
guest/account throttles before delegating to `qa.multiturn.answer_question()`.
The chat messages POST endpoint still stores a student turn without invoking
RAG. Use the QA endpoint for generation and its unanswered-turn retry ID when
needed. Guests use in-memory history; students use encrypted stored history.
See `backend/BACKEND_FIX_PASS_1.md` for request/response contracts and limits.
Frontend integration has not started.

The current settings do not enable a cross-origin frontend CORS policy, although
the dependency may have existed in an earlier environment. Review browser deployment,
CSRF/session origins and the remaining API contract in the approved integration work.
Do not loosen ownership/role checks just to make a client request succeed.

## Running and verifying

From `C:\My_All_Projects\CurriculumAI\backend`:

```powershell
..\.venv\Scripts\python.exe manage.py check
..\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
..\.venv\Scripts\python.exe manage.py migrate --check
```

The server, ingestion worker and deletion worker are separate processes:

```powershell
..\.venv\Scripts\python.exe manage.py runserver
..\.venv\Scripts\python.exe manage.py process_ingestion_queue --watch
..\.venv\Scripts\python.exe manage.py process_pending_deletions --watch
```

Use development `DEBUG=True` only locally, keep `.env` private and retain the same
encryption key while existing chats must remain readable. The console mail backend
is for local development; it displays verification/reset secrets in that development
terminal. SMTP and external AI settings must be supplied for their real operations.
Never put actual credentials in documentation, screenshots, Git or frontend code.

The legacy `verify_models.py` runner refuses populated application/verification/session
tables. **Do not delete a real account, flush the database or bypass this guard.**
Full regression verification needs an isolated PostgreSQL database and pgvector.
Some concurrency tests intentionally use independent committed sessions and remove
only their own fixtures, so database isolation remains important even with TestCase.
Automated tests mock external providers/fetching and do not spend OpenAI credit.

Current audit verification and the exact documented file list are recorded in
`DOCUMENTATION_AUDIT.md`. A preserved baseline compares executable Python ASTs
excluding docstrings/line numbers, while migration files are compared byte for byte.
This checks that documentation changes have not modified application logic.

## Limits to state honestly

This is a backend implementation through Phase 18, with integration and formal
evaluation still ahead. There is no frontend, no OCR/JavaScript crawler, no approximate
vector index, no semantic-entailment checker, no per-user usage dashboard and no
production key-rotation/deployment system. Chunk/retrieval/routing/context parameters
are provisional. Cache throttling is an MVP safeguard, not a distributed abuse-proof
service. OpenAI and website operations can fail; friendly errors preserve that fact.

Before formal evaluation, freeze the approved corpus, prompts, model identifiers and
RAG settings and record representative results. Do not claim a setting was optimized
unless measurements support that claim. Frontend work requires separate approval.
