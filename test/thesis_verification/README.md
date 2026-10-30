# CurriculumAI thesis verification

## Run

From the project root, with Docker Desktop's Linux engine running:

```powershell
.\test\thesis_verification\run_docker_tests.ps1
```

See [the test README](../README.md) for isolation, category commands, troubleshooting,
optional paid system execution and the alternative host-assisted workflow.

## Find the actual assertions

```text
unit_test/U01 ... U06/             Six unit/service scenarios
integration_test/I01 ... I08/      Eight backend integration scenarios
functional_test/FT01 ... FT06/     Six API functional scenarios
edge_case_test/E01 ... E08/        Eight negative/boundary scenarios
browser_test/B_cases.spec.js       Eight synthetic browser scenarios
system_test/S_workflows.spec.js    Three live-provider scenarios (approval required)
shared/                           Common setup, factories and browser fixtures
cases.json                        Procedures, expected outcomes and actual method IDs
MOVE_MAP.json                     Method ownership and assertion-integrity hashes
```

The substantive assertion methods are physically in these case folders, not
forwarders to the remaining regression suite. `cases.json` identifies each exact
module, class and method. Shared setup and factories are defined once in `shared/`.
The 28 backend scenarios reference 83 distinct methods across 87 references; four
checks serve multiple scenarios. Do not add these as independent coverage totals.

`MOVE_MAP.json` is retained because `helpers/check_thesis_layout.py` uses its hashes
to verify unchanged assertions and detect duplicate old definitions. It is an
execution dependency, unlike the removed historical `RELOCATION_MAP.json`.

Default verification expects 36 controlled scenarios to pass; S01-S03 remain
BLOCKED without a separately approved paid run. The default does not execute the
780-test backend regression suite. Generated results appear under `test/reports/`;
read counts before making any passing claim.
