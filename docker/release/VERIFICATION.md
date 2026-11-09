# Release verification

Verified on 7 November 2026 using Docker Desktop Linux Engine 29.8.1 on Windows.
Application source revision was ec05ee7a19165dffc10d43dbad058c01928204fc.
The pre-existing working-tree change excluding Evaluation from Docker builds was
preserved. Application source and development Compose were unchanged.

## Published images

Both tags were pushed with explicit approval and queried successfully through
anonymous Docker Registry manifest requests (HTTP 200).

| Image | OCI index digest |
|---|---|
| sanjanajemi/curriculumai-backend:demo-2026.11.07-1 | sha256:7a07fe06562eefc027f0d54401379b36182b53b504030cb4ae85322020b5f3fa |
| sanjanajemi/curriculumai-frontend:demo-2026.11.07-1 | sha256:9fa512fd5158f1d1f4b1360996fcbb9d26943f7e1e928f0fd012c317df105c9b |

Both target linux/amd64. Attestation manifests have unknown/unknown platform and
are metadata, rather than additional executable architectures. ARM execution has
not been tested.

## Original deployment diagnosis

The previous sanjanajemi/curriculumai:latest tag resolves to
sha256:b734e1e732b7ec5c1133cbb3a7fc5884cf8ac593fd42e98dc752872f0cbc61aa.
Inspection confirmed a Django backend image, no built frontend, and a different
version from the current backend. A disposable network-disabled standalone run
without configuration exited with ImproperlyConfigured naming DJANGO_SECRET_KEY.
This reproduces one failure path. The supervisor's original logs were unavailable,
so the exact historical cause remains unconfirmed. Excluding .env from images is
correct; supplying runtime configuration and the companion services is required.

The development Compose configuration also references locally built image tags
and a local SQL file. Existing database/media volumes are not contained in images.
The release package supplies explicit published tags, runtime configuration, SQL,
health dependencies and a clean knowledge-base provisioning procedure.

## Executed checks

| Check | Result and scope |
|---|---|
| Backend and frontend image builds | PASS, existing Dockerfiles and current source; frontend retains its pre-existing large-chunk build warning |
| Source identity | PASS, all 137 non-media/non-bytecode backend files matched SHA-256 checks against the built image |
| Image contents | PASS, backend media empty, no application .env/dump/sqlite/key files found; frontend built index present and .env absent; non-root users confirmed |
| Environment setup | PASS, fresh keys generated, existing .env overwrite refused; subsequently tested with real registry pull |
| Fresh published-image installation | PASS, copied small package with no source build, explicit pull and up --no-build --pull always, separate project and new volumes |
| Database | PASS, PostgreSQL 17, vector extension 0.8.6, 37 migrations applied; migrate exited 0 |
| Services | PASS, database/backend/frontend healthy, both workers running |
| Browser/proxy/authentication | PASS, real browser assets and session/CSRF login, admin APIs allowed, student denied admin APIs |
| Conversation management | PASS, synthetic create/rename/archive/restore through actual HTTP APIs |
| Desktop/mobile | PASS, actual release UI rendered at desktop and 390px mobile width without JavaScript page errors |
| Missing provider settings | PASS, controlled HTTP 503; no external request |
| Real synthetic PDF ingestion | PASS, administrator upload through frontend proxy, actual worker extraction/embedding and INDEXED status |
| Live Tier 1 | PASS, HTTP 200, one course citation resolving to the synthetic uploaded source, no fallback notice |
| Live Tier 2 | PASS, empty corpus, HTTP 200, EMPTY_CORPUS reason, notice and zero citations |
| Persistence | PASS, exactly two encrypted registered messages and one citation, one source/vector, no guest answer persisted |
| Restart persistence | PASS, isolated backend/frontend restarted, saved answer reopened through sidebar with expanded citation and no additional QA submission |
| Actual examiner laptop / ARM / SMTP | NOT TESTED |
| Formal fixed research corpus | NOT DISTRIBUTED or re-evaluated; obtain permitted materials privately and ingest as documented |

The local-build project was cai-release-verify-20261107 on ports 15173/18000.
The source-free registry-pull project was cai-release-pull-20261107 on ports
15174/18001. Both used their own volumes. Local live AI verification used exactly
the same application image digests as the public release, with temporary external
test instrumentation enforcing usage limits and disabling SDK retries. This
instrumentation is excluded from images and the examiner package.

Initial verification-harness issues were corrected without application changes:
a missing guest CSRF header correctly returned 403; a string-versus-bytes
ciphertext assertion was corrected; history reopening was verified using the
actual sidebar rather than assuming a conversation URL. The final corrected
checks passed. No paid question was manually repeated.

## Approved live API usage

Two QA submissions and four real HTTP attempts, all HTTP 200:

| Operation | Attempts | Model | Usage |
|---|---|---|---|
| Document embedding | 1 | text-embedding-3-small | 28 tokens |
| Query embedding | 1 | text-embedding-3-small | 11 tokens |
| Tier 1 generation | 1 | gpt-6-luna | 986 input, 114 output tokens |
| Tier 2 generation | 1 | gpt-6-luna | 235 input, 382 output tokens |

SDK retries were disabled. No quotation regeneration was required. Generation
totals were 1,221 input and 496 output tokens. Embedding total was 39 tokens.
Monetary cost was not determined because the account's applicable price/billing
record was not independently verified. No additional billable calls were made.
All questions, accounts and the PDF were synthetic. This was deployment smoke
verification, separate from dissertation answer-quality evaluation.

The original development project, records, indexed corpus and media were not
restarted, migrated or modified. No existing volume was deleted. Nothing was
committed or pushed to Git. Only approved application images were published.
