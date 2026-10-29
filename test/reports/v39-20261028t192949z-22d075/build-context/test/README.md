# CurriculumAI: selected 39-case verification

This directory owns all executable backend/frontend test suites and fixtures.
Existing suites were relocated intact without weakening assertions. `cases.json` specifies
the selected checks; `TEST_CASE_MATRIX.md` records
the latest invocation. A test definition, historical pass, current execution and
live-provider result are different evidence. Do not claim success without the run ID.

## Find the actual assertions during the viva

Start with **[TEST_SOURCE_INDEX.md](TEST_SOURCE_INDEX.md)**: every selected ID links
directly to its real class/method or Playwright workflow, including source lines.

```text
test/
  backend/accounts/       Django identity and account-security tests
  backend/chat/           Django encrypted-history, ownership and archive tests
  backend/knowledge/      Django upload and ingestion tests
  backend/qa/             Django retrieval, generation, citations and fallback tests
  backend/config/         Django OpenAPI, environment and security tests
  frontend/unit/          Node.js unit tests
  frontend/browser/       Existing Playwright tests and API fixtures
  unit_test/              U01–U06 selection entry point
  integration_test/       I01–I08 selection entry point
  functional_test/        FT01–FT06 selection entry point
  edge_case_test/         E01–E08 selection entry point
  browser_test/           B01–B08 actual browser workflows
  system_test/            S01–S03 actual live-system workflows (approval required)
```

The short Python category modules group substantive assertions located **inside
this same directory** under `backend/`; no selected scenario imports tests from
the production `backend/` or `frontend/` directories. Production imports still point
to the real application code. Keeping shared fixtures/tests together avoids
duplicated assertions and retains all regression coverage beyond the 39 scenarios.
`RELOCATION_MAP.json` records every old/new path and before/after checksum.
Historical reports/screenshots were not edited or relabelled after relocation.

The frontend's existing `npm test`, `npm run test:e2e` and `npm run test:integration`
commands delegate to these locations. `npm run lint` also checks relocated frontend tests.
Prefer the isolated wrapper below when collecting dissertation evidence.

## Scope and frameworks

| Category | IDs | Method |
|---|---|---|
| Component/service selection | U01–U06 | Existing extraction, chunking, citation, routing and model-selection assertions |
| Backend integration | I01–I08 | Real migrated PostgreSQL/pgvector, storage, ORM and services; AI mocked |
| API functional | FT01–FT06 | Actual DRF APIs, sessions and CSRF; locmem email |
| Negative/boundary | E01–E08 | Invalid inputs, controlled dependency failures, race conditions |
| Browser/UI | B01–B08 | Actual React/Vite, intercepted synthetic API responses |
| Full system | S01–S03 | Real browser, Docker frontend, Django, PostgreSQL, worker and approved live OpenAI |

There are 28 named backend scenarios, eight browser tests and three system tests.
A selected backend scenario can execute multiple existing regression methods with
their real setup, assertions and cleanup. Missing imports, failures and unexpected
skips cannot become passes. Nested-check totals are separate from 39. Some checks
are independently rerun in overlapping scenarios; this is not new unique coverage.
The U grouping follows the requested dissertation selection: U04–U06 reuse service
tests with real database fixtures rather than claiming every U-case is database-free.

I01 adds upload-to-indexed-retrieval verification; I02 reuses the existing full backend
bridge. I06 adds two actual, separately started Django HTTP processes reading the
same committed model settings/session, alongside audit rollback checks. This proves
isolated process-restart persistence, not a restart of the normal application.

## Requirements and historical evidence

The requirement mapping follows
`docs/verification/chapter5-2026-10-23/REQUIREMENTS_MATRIX.md`: FR11 is independent
model configuration, FR12 administrator account management, NFR07 persistent and
request-consistent models. Reconcile these with Chapter 3 before submission.
NFR01 is automated interface evidence, not human usability validation. NFR05
maintainability has structural/regression support but no quantitative acceptance
test; it must not be claimed proven. The matrix maps historical F01–F20 where
evidence overlaps. Existing historical records remain untouched.

## Prerequisites

- Docker Engine/Desktop and Compose v2, with PostgreSQL/pgvector image availability.
- Host Python 3.10+ for the standard-library runner. Django dependencies execute in Docker.
- Compatible Node.js and existing `frontend/node_modules` matching its lockfile.
  If missing, deliberately run `npm ci` in `frontend`; the runner does not install it silently.
- Windows uses installed Edge. Other platforms need the matching Playwright Chromium;
  install deliberately with `npx playwright install chromium` from `frontend` if absent.
- Image building may download public dependencies. Mocked backend execution has
  no external network. No normal application `.env` is loaded for isolated tests.

## Commands

From `C:\My_All_Projects\CurriculumAI`:

```powershell
# 36 isolated selected cases, existing regressions, lint/build/checks; live cases BLOCKED.
.\test\run_all.ps1

.\test\run_all.ps1 -Category unit
.\test\run_all.ps1 -Category integration
.\test\run_all.ps1 -Category functional
.\test\run_all.ps1 -Category edge
.\test\run_all.ps1 -Category backend
.\test\run_all.ps1 -Category browser
.\test\run_all.ps1 -Category regression
.\test\run_all.ps1 -Category checks
.\test\run_all.ps1 -Case I06

# Supply the installed interpreter if python is not on PATH:
.\test\run_all.ps1 -Category browser -Python 'C:\path\to\python.exe'
```

```bash
bash test/run_all.sh --category all
bash test/run_all.sh --case I07
PYTHON=/path/to/python3 bash test/run_all.sh --category browser
```

Both scripts build and provision their own Docker test environment. Do not execute
the selected modules using normal database credentials or a production shell.

## Isolation and cleanup

Each invocation uses a unique `v39-...` Compose project, a tmpfs PostgreSQL instance,
pgvector-enabled template1 and Django's separate `test_verify39_seed` database.
Real migrations run. The image context excludes normal uploaded media, environment
files and logs. No private account, conversation, course file or database is copied.
API keys are blank for mocked tests; SDK guards, an internal-only network and locmem
email prevent unintended external use. Temporary media replaces normal uploads.

The browser uses a fresh local port, no server reuse and no Django proxy. All selected
UI APIs are intercepted; external browser traffic is blocked. Existing browser
regressions exclude `live.spec.js`. No authentication or validation control is disabled.

Finally, only the uniquely named test project is brought down. No `down -v`, ordinary
database reset, normal worker start or application restart is used. Evidence is
retained. This execution removed its 17 exact task-created image tags afterwards;
no normal/base images, volumes or global caches were pruned. Initial failed setup
attempts remain available. A hard interruption may require targeted cleanup of the
recorded verification project; never substitute the normal Compose project name.

## Approved live system execution

Explicit separate approval is required. The operator opt-in command is:

```powershell
.\test\run_all.ps1 -Category system -ApproveLive -LiveEnvFile 'C:\private\provider.env'
# For a single final combined run, use -Category all with the same explicit opt-in.
```

```bash
bash test/run_all.sh --category system --approve-live --live-env-file /private/provider.env
```

Only `OPENAI_API_KEY` and `OPENAI_CHAT_MODEL` are read from the explicitly supplied
private file. Database/email credentials and active database model overrides are not
imported. The test uses that environment model in its own empty database. Keys stay
in runtime memory/environment, outside images, commands, screenshots and reports.

The runner creates a separate `verify39_system` database, synthetic test accounts,
two tiny Scala PDFs, an actual built Docker frontend, an API and independent ingestion
worker. Only its localhost frontend port is published. Backend/worker egress is
enabled only for this approved mode. These workflows never intercept API responses.

S03 runs first, uploading one shared synthetic Scala document and checking that new
evidence is cited. S01 uses that genuinely indexed corpus, asks about recursion,
expands citations and reopens saved history; when run alone, it prepares its own
recursion document. S02 asks an unsupported sourdough question through the guest
workflow and checks real fallback. All content is synthetic verification data,
not Chapter 6's formal educational evaluation.

Test-only instrumentation wraps **real** HTTP transport, never fabricating output.
A flock-protected ledger shared by API/worker enforces the separately approved
2026-10-28 cumulative caps: three document-embedding
batches, four query embeddings, four QA submissions, six Tier 1 calls and three
Tier 2 calls. SDK retries are explicitly zero in these disposable processes. The
ledger wraps the SDK's installed `httpx2` transport, resolves both schema names from
the actual provider classes, and is validated offline. It stops further requests
before a limit can be exceeded and records HTTP status,
request IDs, model names and actual provider token usage. No test retry is enabled;
the first live failure stops the remaining scenarios. Do not repeat a paid run without
new approval: a new isolated invocation is not a continuation of its budget. For an
explicitly approved continuation, pass `-ResumeBudget '<prior run>/results/provider-usage.json'`
(or `--resume-budget`). Old attempts are carried forward, never reset.

## Reports and screenshots

Each `test/reports/<run-id>/` contains:

- `logs/`: real terminal output and failed setup attempts.
- `results/summary.json`: UTC dates, revision, working-tree/source hashes, commands,
  exit codes, selected-case statuses and limitations.
- `results/backend-cases.jsonl`: executed assertions underlying each backend scenario.
- `results/selected-cases.xml`: aggregate JUnit. JSON/Markdown retain BLOCKED and
  NOT_EXECUTED; JUnit represents them as explanatory skipped entries.
- `results/browser.json`, `browser.xml`, `browser-html/index.html`: selected UI results.
  `regression-browser.*` and `system.*` identify their respective executions.
- `results/provider-usage.json`: actual live usage and enforced counters, when executed.
- `screenshots/`: genuine Playwright screenshots; traces are disabled to protect credentials.
- `SUMMARY.md`: readable matrix and historical F01–F20 mapping.

`test/TEST_CASE_MATRIX.md` and `test/reports/latest.json` refer to the latest invocation,
not merged unrelated results. Partial runs leave other cases NOT_EXECUTED. A default
`all` run may exit zero with three live cases BLOCKED: this means the isolated portion
succeeded, not that all 39 passed. Inspect counts before citing evidence.

These tests do not establish live SMTP delivery, every model's availability, semantic
faithfulness, educational effectiveness, load capacity, comprehensive penetration
resistance or human usability. Such claims require separate evidence.

## Final consolidated evidence

The historical 36-case isolated/regression pass and three-case live pass have
separate run identities. Their existing reports retain their original source paths.
Relocation changes test paths/configuration, so do not merge an old layout with a
new execution or present old evidence as a fresh post-relocation run. For compatible
new runs, consolidate without inventing a single execution:

```powershell
python test/helpers/merge_reports.py <isolated-run-id> <approved-live-run-id>
```

The merger checks application hashes across runs and against current files, retains
each case's source run, and writes `reports/FINAL_RESULTS.json`, JUnit,
`FINAL_SUMMARY.md` and `TEST_CASE_MATRIX.md`. Later actual failures cannot be hidden
behind earlier passes. `reports/EXECUTION_REVIEW.md` explains initial setup failures,
the failed live attempts and equivalent retests. Original outputs remain unchanged.
Only test infrastructure was corrected; application logic and normal services were
not changed. The reports state actual cumulative usage, including the earlier paid
embedding attempts, and distinguish this verification from educational evaluation.
