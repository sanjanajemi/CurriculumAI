# Execution review — 28 October 2026

## Final selected outcomes

All 39 selected scenarios have passing execution evidence, consolidated across two
successful portions, not represented as a single 39-case invocation:

- `v39-20261028t071200z-c653d5`: U01–U06, I01–I08, FT01–FT06, E01–E08 and B01–B08 passed.
  The 28 backend scenarios executed 87 regression-method checks, including independently
  repeated checks where selections overlap. Eight selected mocked browser cases passed.
- `v39-20261028t075257z-09a3dd`: S03, S01 and S02 all passed using actual React/Django,
  PostgreSQL/pgvector, an independent ingestion worker and live OpenAI.
- `FINAL_RESULTS.json` retains the actual source run per case. The merger verified
  that application source hashes match across executions and against current files.

The first run also passed all 780 existing backend regressions, 31 frontend unit tests
and 160 existing mocked browser tests, with no browser retries, skips or flaky results.
ESLint, production build, Django checks and migration-drift checks passed. The build
retains its existing bundle-size warning. These totals overlap selected coverage and
must not be presented as counts of unique new test scenarios.

## Honest failure and retest history

Initial runner setup attempts are preserved under their own `v39-...` directories.
They exposed Windows environment/Compose naming, test-only Django MAILERS settings,
Playwright module/filter setup and report-field issues. They did not change application
logic. Live preparation additionally required the installed SDK's `httpx2` transport,
host publishing on a non-internal frontend network and readiness retry handling.
All these setup attempts made zero provider requests until the two attempts below.

| Earlier execution | Actual failure | Paid use | Equivalent successful retest |
|---|---|---|---|
| `v39-20261028t073400z-12ad5e`, S01 | Test navigated before logout completed; CSRF bootstrap was observed but logout POST was cancelled. Student login waited for a form while the browser retained the administrator session. | One successful document embedding; no QA/generation. | Logout now explicitly waits for `/login`; final S03 and S01 complete the real role transition and student workflow. |
| `v39-20261028t074147z-dbecb7`, S03 | Test-only budget guard recognised the base schema name rather than the real `course_grounded_answer` subclass name, raising before generation HTTP dispatch. Django correctly returned controlled `PROVIDER_FAILURE` at `PROVIDER_REQUEST` after successful retrieval. | One additional document embedding, one query embedding and one QA submission; zero generation HTTP calls. | Guard derives both names from actual adapter classes. Offline mocked transport verified both schemas; final S03 returned a valid cited Tier 1 answer. |

The second failure correlation ID was `59efa83957fc4e96a7ba55c53bb5ded1`.
It was an instrumentation error, not a demonstrated production defect. No application
code was changed. The failed outputs remain unchanged and are not described as passes.

The initial two-batch/three-question budget was not exceeded. After those failures,
the user explicitly approved cumulative caps of 3 document batches, 4 query embeddings,
4 QA submissions, 6 Tier 1 calls and 3 Tier 2 calls, with SDK retries fixed at zero.
The prior ledger was inherited by the final run rather than reset. S03 and S01 shared
one genuinely uploaded/indexed synthetic Scala document to avoid redundant ingestion.

## Actual cumulative API accounting

Authoritative ledger:
`v39-20261028t075257z-09a3dd/results/provider-usage.json`.

| Operation | Actual | Approved cap |
|---|---:|---:|
| Document-embedding batches / HTTP attempts | 3 | 3 |
| Query embeddings / HTTP attempts | 4 | 4 |
| QA submissions to Django | 4 | 4 |
| Tier 1 generation / HTTP attempts | 3 | 6 |
| Tier 2 generation / HTTP attempts | 1 | 3 |
| SDK retries | 0 | 0 |

Eleven real provider HTTP attempts were recorded; all returned HTTP 200. The earlier
guard failure occurred before generation HTTP dispatch and is not an extra generation
attempt. Embeddings used `text-embedding-3-small`; all four generation responses
reported `gpt-6-luna`, matching the privately supplied environment selection.

- Embedding tokens: **224 total** (including earlier paid setup attempts).
- Generation input tokens: **3,337**.
- Generation output tokens: **818**, including **190 reasoning tokens**.
- Generation total tokens: **4,155**. Reasoning tokens are already included, not added again.
- Exact currency cost is not inferred from token counts; consult provider billing.

The shared ledger stopped no legitimate request and never exceeded a cap. Offline
boundary/transport selfchecks used temporary ledgers and mocked transport, so their
simulated counts are excluded from this actual provider ledger.

## Authentic visual evidence

- Final live `screenshots/S01.png`: reopened registered answer with expanded citations.
- Final live `screenshots/S03.png`: newly uploaded material cited in a Tier 1 answer.
- Final live `screenshots/parameters39.pdf-indexed.png`: administrator source indexed.
- Final live `screenshots/S02.png`: actual generated Tier 2 reply, captured after the
  chat scrolled down. It shows the lower reply rather than the top label/notice.
  Those controls were asserted in the real test; `B05.png` in the isolated run separately
  shows their rendering with a clearly documented simulated API. Do not misrepresent
  either screenshot's scope. No further API calls were made to improve screenshot framing.

Screenshots were visually inspected. They contain synthetic identifiers and course
content only; no real student history or credentials. Earlier failure screenshots
remain within their own run folders.

## Safety, reproducibility and limits

The normal application database, files, containers, workers and model settings were
not modified or restarted. Each disposable project used its own database and media.
All test containers/networks were removed; temporary databases, runtime credentials
and media were disposed. Seventeen exact task-created image tags were removed without
force or prune; normal/base images and global build caches were untouched. No application migrations were applied. Nothing was committed
or pushed. Reports contain no actual API keys or real private student data.

The individual run summaries record UTC dates, commands, source hashes, dirty-tree
identity and exit codes. Windows orchestration and Linux Docker services were executed;
PowerShell and Bash script syntax was checked. A separate Linux/macOS host execution
was not performed. Human usability, educational usefulness, semantic faithfulness,
live SMTP delivery and broad security assurance are not established by these tests.

## Concise Chapter 5 verification summary

On 28 October 2026, all 39 selected verification scenarios passed across identifiable
isolated and live-system executions with matching application source hashes. Backend
checks used real PostgreSQL/pgvector with mocked external providers; eight browser
scenarios used simulated API contracts. Three additional workflows exercised actual
React, Django, ingestion and OpenAI integration using disposable accounts and synthetic
course material. The existing 780 backend, 31 frontend unit and 160 browser regressions
also passed. Earlier test-infrastructure failures and their successful retests were
retained. These results establish the exercised software workflows, not educational
effectiveness or independent factual correctness, which require separate evaluation.
