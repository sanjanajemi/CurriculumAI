# CurriculumAI dissertation verification tests

This folder owns the **39 selected scenarios** in
`CurriculumAI_Software_Test_Cases.docx`, supplied on 28 October 2026.
The Word document was read but not modified. Its SHA-256 is recorded in `MOVE_MAP.json`.

The actual test implementations were permanently moved here. These are not short
forwarders to tests elsewhere. Setup methods, synthetic factories and browser API
fixtures are in `shared/`; the category folders contain the real actions/assertions.
No thesis case imports test implementations from `test/backend/`, `test/frontend/`
or the former `test/fixtures/integration.py`.

## Find a case during the viva

Open [TEST_SOURCE_INDEX.md](TEST_SOURCE_INDEX.md), choose the ID, and follow its
links directly to the assertion methods.

```text
thesis_verification/
  unit_test/U01 ... U06/             6 unit/service scenarios
  integration_test/I01 ... I08/      8 integration scenarios
  functional_test/FT01 ... FT06/     6 functional scenarios
  edge_case_test/E01 ... E08/        8 error/boundary scenarios
  browser_test/B_cases.spec.js       8 actual Playwright workflows
  system_test/S_workflows.spec.js    3 real-provider workflows (approval required)
  shared/                           Setup, factories, contexts and UI fixtures
  cases.json                        Procedures, acceptance conditions and method IDs
  MOVE_MAP.json                     Original/new IDs and unchanged method AST hashes
  run_tests.ps1                     Isolated thesis-only entry point
```

The backend scenarios reference **83 distinct assertion methods** across 87 check
references. Four checks support more than one scenario; each has one physical
implementation, linked from both IDs. For example, the ownership rejection check
used by FT03 and E07 is stored once under FT03. Do not duplicate the assertion or
add these overlapping counts as unique tests.

## Run only the thesis scenarios

From the project root, with Docker Desktop, Python and frontend dependencies ready:

```powershell
.\test\thesis_verification\run_tests.ps1
.\test\thesis_verification\run_tests.ps1 -Category unit
.\test\thesis_verification\run_tests.ps1 -Category integration
.\test\thesis_verification\run_tests.ps1 -Category functional
.\test\thesis_verification\run_tests.ps1 -Category edge
.\test\thesis_verification\run_tests.ps1 -Category browser
.\test\thesis_verification\run_tests.ps1 -Category integration -Case I03
```

If needed, append `-Python 'C:\path\to\python.exe'`.
On Bash: `bash test/run_all.sh --scope thesis`.

The common runner provisions a disposable PostgreSQL/pgvector database, temporary
media and synthetic identities. Provider constructors and external networking are
blocked in backend tests; email is in-memory. UI tests use an isolated Vite server
and simulated APIs. Normal application services, volumes and data are not used.
The default runs **36 isolated scenarios plus checks** and leaves S01–S03 BLOCKED.
A zero exit code does not mean that all 39 ran. Read actual status counts.

S01–S03 require separate live-provider approval and an explicit private environment
file, using the unchanged budgeted runner. No new paid execution is authorised by
this reorganisation. Earlier paid passes remain historical evidence, not results
for the newly arranged source files.

## Broader regression coverage

Other regression assertions remain outside this folder under `test/backend/`
and `test/frontend/`. Shared setup has one implementation here and may also be
imported by those regression tests. The full runner includes the moved regression
methods once, preserving all 780 original backend checks. The two additional I01/I06
checks remain part of selected thesis verification. The 31 frontend unit and 160
broader browser tests are retained separately.

Use `test/run_all.ps1` for both thesis verification and the broader regressions.

## Evidence and preservation

Every invocation writes dated logs, JSON/JUnit results, source fingerprints and
screenshots to `test/reports/<run-id>/`. Historical results and the supplied Word
file were not rewritten. `test/TEST_CASE_MATRIX.md` describes the latest execution,
which may be partial. Never represent test definitions or old passes as a fresh run.

Check source ownership without running tests or contacting providers:

```powershell
python test/helpers/check_thesis_layout.py
python test/helpers/source_index.py
```
