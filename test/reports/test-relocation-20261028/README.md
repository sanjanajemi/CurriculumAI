# Test relocation verification — 28 October 2026

34 Django test modules and 19 frontend test/fixture files were moved into the root test/
directory. All 53 original source files were removed only after verified copying.
780 Python test-method definitions and the original JavaScript test bodies are retained.
Imports and test runners point at the new packages; four source-relative temporary-media
expressions in two knowledge test files now use the original backend BASE_DIR/media location.
No assertions or application functionality changed.

## Actual fresh execution

Run: `v39-20261028t193358z-458621`. Git revision: `129ee5ebfef7d527d2a99d006ccd9335266015ab` plus recorded working-tree hashes.
Started UTC: 2026-10-28T19:33:58.484156+00:00. Finished UTC: 2026-10-28T19:44:48.933892+00:00.

- Selected backend scenarios: 28 passed.
- Selected mocked browser scenarios: 8 passed.
- Existing full Django regressions: 780 passed.
- Existing frontend unit tests: 31 passed.
- Existing browser regressions: 160 passed, zero skipped/flaky/unexpected.
- Application ESLint and relocated-test ESLint: passed.
- Production build: passed (existing bundle-size warning remains).
- Django system checks and migration-drift check: passed.
- Live-provider S01–S03: blocked intentionally; no new OpenAI or email-provider calls.
- Source files changed during execution: none.
- Disposable project cleanup: passed; normal services/data were not targeted.

Selected scenarios reuse regression checks. Do not add the counts as unique test coverage.
Historical paid system results were not rerun or represented as post-relocation evidence.

## Navigation and preserved evidence

- [Actual test method index](../../TEST_SOURCE_INDEX.md)
- [Exact old/new paths and checksums](../../RELOCATION_MAP.json)
- [Fresh execution summary](../v39-20261028t193358z-458621/SUMMARY.md)
- [Retained failed fixture-path attempt](../v39-20261028t192949z-22d075/INTERRUPTED.md)

The initial relocated backend attempt failed because two fixtures derived media from
__file__; its original failure records remain. A fresh corrected run above passed.
3,673 historical execution artifacts were checksum-verified unchanged. Historical
paths resolve through RELOCATION_MAP.json, rather than rewriting original evidence.

Nothing staged, committed or pushed by this work. No application migrations, normal
container restart, database reset, volume deletion or unrelated cleanup was performed.
