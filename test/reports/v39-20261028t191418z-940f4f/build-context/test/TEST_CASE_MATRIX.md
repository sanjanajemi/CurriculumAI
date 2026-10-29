# Final selected verification evidence

Revision: `129ee5ebfef7d527d2a99d006ccd9335266015ab` plus recorded working-tree hashes.

**Consolidated evidence across named runs; not a claim of one 39-case execution.**
All contributing application hashes match the current files. Test-only corrections and earlier failures remain recorded.

Outcomes: {'PASS': 39, 'FAIL': 0, 'SKIP': 0, 'BLOCKED': 0, 'NOT_EXECUTED': 0}

| ID | Category | Requirements | Test file/function | Expected | Actual | Status | Run / evidence |
|---|---|---|---|---|---|---|---|
| U01 | unit_test | FR08, NFR06 | test/unit_test/test_U_cases.py::SelectedCases.test_U01 | Document extraction preserves text and locations | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| U02 | unit_test | FR08, NFR06 | test/unit_test/test_U_cases.py::SelectedCases.test_U02 | Chunk size, overlap, ordering and metadata | 4 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| U03 | unit_test | FR03, NFR02 | test/unit_test/test_U_cases.py::SelectedCases.test_U03 | Citation marker and contiguous quotation validation | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| U04 | unit_test | FR02, FR03, FR04 | test/unit_test/test_U_cases.py::SelectedCases.test_U04 | Controlled whole-question judgements override similarity alone | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| U05 | unit_test | FR04, FR05 | test/unit_test/test_U_cases.py::SelectedCases.test_U05 | Fallback categories and protected errors remain distinct | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| U06 | unit_test | FR11, NFR07 | test/unit_test/test_U_cases.py::SelectedCases.test_U06 | Request-local independent tier model snapshots | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I01 | integration_test | FR02, FR08, NFR03 | test/integration_test/test_I_cases.py::SelectedCases.test_I01 | Synthetic PDF upload to indexed pgvector retrieval | 1 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I02 | integration_test | FR01, FR03, FR07, FR08, NFR04 | test/integration_test/test_I_cases.py::SelectedCases.test_I02 | Retrieved upload to validated encrypted answer and citations | 1 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I03 | integration_test | FR03, FR05, NFR03 | test/integration_test/test_I_cases.py::SelectedCases.test_I03 | One quotation repair and exhausted repair recovery | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I04 | integration_test | FR07, NFR04 | test/integration_test/test_I_cases.py::SelectedCases.test_I04 | Private history encryption and denial before decryption | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I05 | integration_test | FR03, FR09, NFR02 | test/integration_test/test_I_cases.py::SelectedCases.test_I05 | Historical citations survive source deletion | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I06 | integration_test | FR11, NFR07 | test/integration_test/test_I_cases.py::SelectedCases.test_I06 | Tier models, audit, rollback and real Django process restart | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I07 | integration_test | FR08, NFR03 | test/integration_test/test_I_cases.py::SelectedCases.test_I07 | Concurrent duplicate registration and worker exclusion | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| I08 | integration_test | FR02, NFR03 | test/integration_test/test_I_cases.py::SelectedCases.test_I08 | Real cosine-distance ranking and indexed-source eligibility | 1 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT01 | functional_test | FR06, NFR04 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT01 | Student registration, verification, authentication and account lifecycle | 7 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT02 | functional_test | FR01, NFR04 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT02 | Guest answers create no registered conversation records | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT03 | functional_test | FR01, FR07, NFR04 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT03 | Continue, reopen, rename and delete owned conversations | 5 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT04 | functional_test | FR03, NFR02 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT04 | Tier 1 labels, trusted source identity and locations | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT05 | functional_test | FR04, FR05, NFR02 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT05 | Tier 2 unsupported-question notices and citation exclusion | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| FT06 | functional_test | FR12, NFR04 | test/functional_test/test_FT_cases.py::SelectedCases.test_FT06 | Administrator authentication, account changes and permissions | 5 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E01 | edge_case_test | FR08, NFR03, NFR04 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E01 | Invalid structure, formats and actual byte overflow rejected | 4 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E02 | edge_case_test | FR08, NFR04 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E02 | Unsafe destinations and redirects rejected before connection | 4 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E03 | edge_case_test | FR08, NFR03 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E03 | Duplicate protection, invalid vectors, failure isolation and retry | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E04 | edge_case_test | FR02, FR04, FR05 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E04 | Empty corpus and partial or absent support remain distinct | 3 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E05 | edge_case_test | FR03, FR05, NFR02 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E05 | Fabricated, duplicate, inconsistent and altered citations rejected | 4 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E06 | edge_case_test | FR05, NFR04 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E06 | Provider, safety, encryption, access and persistence failures protected | 5 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E07 | edge_case_test | FR07, FR12, NFR04 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E07 | Owner-only history, administrator restrictions and CSRF | 4 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| E08 | edge_case_test | FR03, FR05, FR09, NFR03 | test/edge_case_test/test_E_cases.py::SelectedCases.test_E08 | Stale evidence rejected and recovered without rejected content | 2 real regression checks executed; PASS. | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/backend-cases.jsonl |
| B01 | browser_test | FR06, NFR01 | test/browser_test/B_cases.spec.js::B01 | Registration, verification and login interface | B01 — student registration, verification, logout and login interface | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B02 | browser_test | FR01, NFR01, NFR02 | test/browser_test/B_cases.spec.js::B02 | Guest submission, loading, answer and tier display | B02 — guest submission, pending state, answer and tier identification | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B03 | browser_test | FR07, NFR01 | test/browser_test/B_cases.spec.js::B03 | Conversation navigation, reopening, rename and deletion | B03 — conversation navigation, reopen, rename and confirmed deletion | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B04 | browser_test | FR03, FR09, NFR02 | test/browser_test/B_cases.spec.js::B04 | Expandable citations after source deletion | B04 — expanded citations retain historical metadata after source deletion | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B05 | browser_test | FR04, FR05, NFR02 | test/browser_test/B_cases.spec.js::B05 | Tier 2 labels and all reason-specific notices | B05 — all six external fallback explanations appear without course citations | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B06 | browser_test | FR08, FR10, NFR01 | test/browser_test/B_cases.spec.js::B06 | Administrator source states, stages and aggregate usage | B06 — source lifecycle, ingestion stages and aggregate usage displays | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B07 | browser_test | FR11, NFR07 | test/browser_test/B_cases.spec.js::B07 | Independent Tier 1 and Tier 2 settings interface | B07 — independent tier model controls, confirmation and saved API contract | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| B08 | browser_test | FR06, NFR01 | test/browser_test/B_cases.spec.js::B08 | Registration avoids unavailable deferred chat bundle | B08 — registration opens chat without requesting an unavailable old deferred bundle | PASS | v39-20261028t071200z-c653d5; test/reports/v39-20261028t071200z-c653d5/results/browser.json |
| S01 | system_test | FR01, FR03, FR07 | test/system_test/S_workflows.spec.js::S01 | Real student Tier 1 answer, citations and reopened history | S01 â€” live Tier 1 answer, expanded citations and reopened registered history (real isolated services and live provider) | PASS | v39-20261028t075257z-09a3dd; test/reports/v39-20261028t075257z-09a3dd/results/system.json |
| S02 | system_test | FR04, FR05 | test/system_test/S_workflows.spec.js::S02 | Real external Tier 2 fallback and notice | S02 â€” live unsupported question routes to labelled external answer (real isolated services and live provider) | PASS | v39-20261028t075257z-09a3dd; test/reports/v39-20261028t075257z-09a3dd/results/system.json |
| S03 | system_test | FR02, FR03, FR08 | test/system_test/S_workflows.spec.js::S03 | Real administrator upload, worker indexing and cited retrieval | S03 â€” live administrator upload, independent worker and newly cited evidence (real isolated services and live provider) | PASS | v39-20261028t075257z-09a3dd; test/reports/v39-20261028t075257z-09a3dd/results/system.json |

## Historical mapping

| Historical ID | Selected scenarios |
|---|---|
| F01 | I07 |
| F02 | I07 |
| F03 | E03 |
| F04 | I08 |
| F05 | U04 |
| F06 | U04 |
| F07 | U06 |
| F08 | E08 |
| F09 | U05 |
| F10 | U03 |
| F11 | U03 |
| F12 | I03 |
| F13 | I03 |
| F14 | I04 |
| F15 | E07 |
| F16 | I02 |
| F17 | B04 |
| F18 | B06 |
| F19 | B07 |
| F20 | B08 |

## Interpretation

- U/I/FT/E use controlled external providers; B uses intercepted APIs; S uses real isolated services and live OpenAI.
- Initial failed attempts remain intact. Later equivalent passes do not rewrite them.
- Source and test fingerprints remain available per run; only application hashes must match across consolidation.
- Requirement IDs follow the repository verification matrix; NFR05 maintainability is not quantitatively proven.
- These synthetic software checks are separate from Chapter 6 educational evaluation.
