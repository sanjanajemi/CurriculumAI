# CurriculumAI tests

## Run the thesis verification using Docker only

From the project root, with Docker Desktop's Linux engine running:

```powershell
.\test\thesis_verification\run_docker_tests.ps1
```

Each command prints one concise line of actual selected-case counts, for example
`UNIT: 6 passed, 0 failed`. Nonzero blocked/skipped/unexecuted counts and execution
failures are also shown. Full Docker/test output is retained in each run's
`docker-output.log` and `image-build.log`; add `-Detailed` to display it while running.
Concise output changes presentation only, not test assertions or failure exit codes.

The host needs Docker Compose and PowerShell only. Python, Node.js, npm,
PostgreSQL/pgvector and Chromium run inside the test images. The first build
requires internet access to download dependencies.

The default runs 28 backend scenarios, eight synthetic browser scenarios and
lint/build/Django checks. S01-S03 need real OpenAI requests and remain BLOCKED
unless separately approved. A successful default result is 36 PASS, 0 FAIL,
3 BLOCKED; it does not mean all 39 were executed.

```powershell
# One category or scenario
.\test\thesis_verification\run_docker_tests.ps1 -Category integration
.\test\thesis_verification\run_docker_tests.ps1 -Category integration -Case I03

# Offline startup check: fake key, no uploads or questions, no provider requests
.\test\thesis_verification\run_docker_tests.ps1 -CheckLiveStartup

# Optional broader regression run; not needed for thesis-only verification
.\test\thesis_verification\run_docker_tests.ps1 -FullRegression
```

On other operating systems, from the project root:

```sh
docker compose -p cai-thesis-review --env-file test/fixtures/empty.env -f test/compose.docker.yaml up --build --abort-on-container-exit --exit-code-from verifier
docker compose -p cai-thesis-review --env-file test/fixtures/empty.env -f test/compose.docker.yaml down --remove-orphans
```

## Folder responsibilities

- `thesis_verification/`: actual selected thesis assertions, browser/system workflows,
  shared fixtures and `cases.json` with procedures, expected outcomes and method IDs.
- `backend/`: remaining Django regression tests.
- `frontend/`: remaining frontend unit/browser tests and their configuration.
- `helpers/`: test selection, isolation, execution, reporting and live-budget guards.
- `fixtures/`: synthetic database initialisation and empty environment configuration.
- `package.json`: ES-module scope for JavaScript test files; dependencies are resolved
  from the frontend package.
- `Dockerfile.thesis`, its `.dockerignore`, and `compose.docker.yaml`: Docker-only runtime.
- `compose.docker.live.yaml`: separate, explicitly enabled live-provider supplement.
- `Dockerfile`, `compose.verify.yaml`, `compose.system.yaml`, `run_all.ps1` and
  `run_all.sh`: supported alternative workflow using host Python/Node/browser tools.

The two Docker workflows are alternatives, not configurations to merge together.
Do not run either test project against normal application credentials or volumes.

## Isolation and output

Each Docker-only invocation creates a unique test project, a tmpfs PostgreSQL
instance, temporary media and synthetic accounts. No normal application ports,
source mounts, data volumes or Docker socket are used. Default tests have no
provider key, use in-memory email and an internal-only network; synthetic browser
responses are intercepted. The image excludes real environment files, uploaded
media, host dependencies and old reports. Only the report directory is a writable
host mount. The launcher removes its own containers and network after execution.

The runner recreates `test/reports/<run-id>/` with dated logs, JSON/JUnit/HTML
results, screenshots and source-image SHA-256 fingerprints. These generated files
are not needed for later runs and may be deleted after reviewing them. Git history
is excluded from the image; use the fingerprint as the precise tested image-source
identity. Never describe blocked tests, historical passes or mocked integrations as
fresh live-provider passes.

## Optional live system tests

Only after explicitly approving a new paid execution:

```powershell
.\test\thesis_verification\run_docker_tests.ps1 -ApproveLive -LiveEnvFile '.\.env'
```

Only the runtime OpenAI key/model are supplied from that private file. Credentials
are not copied into the image or reports. The environment remains disposable and
uses synthetic Scala documents/questions. Django, the separate ingestion-worker
process, built React frontend and Chromium run in the verifier, with PostgreSQL in
its own container. These system tests do not intercept API responses.

The guard caps a fresh approved run at three document-embedding batches, four query
embeddings, four QA submissions, six Tier 1 calls and three Tier 2 calls, with zero
SDK retries. Tests stop at the first live failure. Do not restart a paid execution
without new approval. A new run does not resume an earlier run's budget.

## Alternative host-assisted commands

This workflow additionally needs host Python, compatible Node.js, frontend
`npm ci` dependencies and Edge on Windows or matching Playwright Chromium elsewhere.
Django dependencies still run in Docker.

```powershell
# Thesis-only selection
.\test\thesis_verification\run_tests.ps1
# Full selected and broader regression verification
.\test\run_all.ps1
# A single scenario
.\test\run_all.ps1 -Case I03
```

On Bash: `bash test/run_all.sh --scope thesis`.
Frontend npm scripts continue to reference the tests in this folder.

## Troubleshooting and evidence limits

- Engine unavailable: start Docker Desktop using Linux containers.
- Build failure: check Docker's dependency-download/proxy access.
- Test failure: read the actual run logs; do not weaken assertions or silently retry
  paid calls. Interrupted runs require cleanup of their specific test project only.
- `MOVE_MAP.json` is required by the integrity checker; retain it and `cases.json`.
- These tests do not establish human usability, educational effectiveness, live
  SMTP delivery, load capacity or every generation model's availability.

Historical reports, relocation records, generated navigation indexes and standalone
report/index generators were removed during the requested test-folder cleanup.
Startup instructions are consolidated in this README.

## Latest thesis-only cleanup verification

Executed on 29 October 2026 using:

```powershell
.\test\thesis_verification\run_docker_tests.ps1
```

Run ID: `docker-thesis-20261029t210212z-49c2ed`.
Image-source SHA-256:
`a4230feb0ab90b77960f60b3d9e78c267161eec2d47e9325f9562ef014f6ac47`.

- Backend thesis scenarios: 28 passed, 0 failed.
- Synthetic browser thesis scenarios: 8 passed, 0 failed.
- Live system scenarios S01-S03: 3 BLOCKED; no new real-provider execution.
- ESLint (application and tests), production build, Django checks and migration
  drift checks: passed.
- The 780-test regression suite was not run.
- No OpenAI/email-provider calls, application service changes or persistent-data changes.
- The isolated test containers/network were removed.

All 201 retained non-README files matched their pre-cleanup SHA-256 checksums.
The generated execution reports were reviewed and then removed as requested; this
README retains the concise result. Rerunning the command creates new detailed output.
