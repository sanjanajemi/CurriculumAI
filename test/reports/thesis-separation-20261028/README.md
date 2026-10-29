# Thesis test separation verification

The supplied CurriculumAI_Software_Test_Cases.docx defines 39 scenarios. Actual test
methods/workflows were permanently relocated into test/thesis_verification, preserving
separate unit, integration, functional, edge, browser and system categories.

## Source preservation

- 83 distinct backend methods moved, with 87 scenario references (four checks are shared).
- Actual method bodies are in category/case-ID modules, not forwarding files.
- Every moved method retains its original AST hash, recorded in MOVE_MAP.json.
- All 780 original regression method bodies were independently compared and unchanged.
- 699 original regression definitions remain outside the thesis folder; the full runner
  includes the 81 moved regression members once, retaining the original count of 780.
- The existing two I01/I06 additions are in thesis integration cases.
- Eight selected browser workflows and three live-system workflows were moved intact.
- Shared setup and browser fixtures have one internal implementation; broader regressions
  may reuse those fixtures, while thesis cases import no outside test implementations.
- Old forwarding category directories, the old manifest and superseded helper copies removed.
- Original Word file, historical named execution records and application source unchanged.

## Real execution evidence

Focused thesis-only backend run: v39-20261028t210434z-40588d — 28 PASS.
Full verification run: v39-20261028t214535z-42f2c5.
Started UTC: 2026-10-28T21:45:35.568008+00:00. Finished UTC: 2026-10-28T21:56:06.953166+00:00.
Git revision: 129ee5ebfef7d527d2a99d006ccd9335266015ab plus recorded working-tree fingerprints.

| Verification | Actual result |
|---|---|
| Selected thesis backend | 28 PASS |
| Selected thesis browser | 8 PASS |
| Paid-provider system cases | 3 BLOCKED intentionally; not rerun |
| Original backend regression suite | 780 PASS |
| Frontend unit suite | 31 PASS |
| Broader browser regressions | 160 PASS; no skips, flaky or unexpected results |
| ESLint (application and all test JS) | PASS |
| Production build | PASS; existing bundle-size warning remains |
| Django checks/migration drift | PASS |
| Application source changed during execution | None |
| External provider calls | 0 |
| Disposable project cleanup | PASS |

Overlapping selected/regression counts are not additional unique tests. Historical
paid-provider results were preserved and are not described as new executions.
Normal services, persistent application data and credentials were not used or modified.
Nothing was staged, committed or pushed.

## Navigation

- [Thesis suite instructions](../../thesis_verification/README.md)
- [Actual assertion methods](../../thesis_verification/TEST_SOURCE_INDEX.md)
- [Method move map](../../thesis_verification/MOVE_MAP.json)
- [Full execution summary](../v39-20261028t214535z-42f2c5/SUMMARY.md)
- [Structural verification](structural-verification.json)

Thesis-only command from project root:

```powershell
.\test\thesis_verification\run_tests.ps1
```

The default runs 36 isolated cases and checks, with no paid-provider requests.
Use test/run_all.ps1 for selected cases plus the broader regression suites.
