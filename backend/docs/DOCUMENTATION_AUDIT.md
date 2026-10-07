# Backend documentation audit — through Phase 18

Date: 7 October 2026. This is a documentation audit, not a new implementation phase.
Frontend work has not started.

## Documentation standard

Module docstrings identify responsibility, owning app and layer boundaries. Class
and method docstrings describe contracts and relevant security/side effects. Important
entry points include inputs, returns, safe failures and database/network effects.
Inline comments explain reasoning at non-obvious branches. Existing type hints are
retained; trivial assignments/loops are not annotated merely to restate Python.

Start with [the viva guide](VIVA_GUIDE.md), then follow its code reading map. It includes
architecture/data diagrams, the ingestion and question flow, provisional parameters,
security/privacy boundaries, concurrency/deletion reasoning and rehearsal questions.
It distinguishes implemented backend services from the absent final QA HTTP endpoint.

## Main improvements

- Email-only identity, password hashing, code verification and session/CSRF protection.
- Role/owner authorization before chat decryption; record-bound Fernet payloads.
- Safe source upload, private storage and DNS/IP-pinned SSRF-protected website extraction.
- Conservative cleaning, overlapping character chunks and source-location metadata.
- Validated provider batches and fixed pgvector dimension/model consistency.
- FIFO queue, PostgreSQL session advisory locks, attempt cancellation and short transactions.
- Exact cosine retrieval, INDEXED eligibility and provisional tier-routing policy.
- Grounded generation, citation provenance checks and honest validation limits.
- Distinct Tier 2 fallback reasons without course citations; bounded multi-turn context.
- Two-minute source-deletion grace, recoverable storage cleanup and historical snapshots.
- Distinct SQL usage counts without chat decryption or per-user reporting.
- Regression test scenarios and concise fixture/mock explanations.

## Verification

The audit baseline covered 126 existing Python files. Documentation now covers all
113 non-migration modules, 212 classes and 936 functions/methods, including tests and
small application scaffolds. Important functions receive fuller contracts; simple
accessors/tests retain short descriptions so code remains readable.

Every edited file's executable abstract syntax tree was compared with the captured
baseline after excluding only docstrings and location metadata. No executable AST
change was found: imports, parameters/defaults, algorithms, field definitions,
constraints, URLs and security checks remain identical. The 13 migration Python files
(including package markers) are byte-for-byte unchanged. No dependency, environment,
model, endpoint or migration-operation change was made.

Django checks against normal backend configuration:

```text
manage.py check                         System check identified no issues.
manage.py makemigrations --check --dry-run  No changes detected.
manage.py migrate --check               Exit status 0.
```

The real configured database contains an administrator account. Its restricted
application role cannot create test databases, so the audit uses an isolated temporary
PostgreSQL 17 server under the ignored workspace media directory, listening only on
127.0.0.1:55437. pgvector is enabled there, unchanged migrations are applied from scratch,
and the existing verify_models.py suite runs against the empty isolated database.
Only process environment overrides select this database; project settings/.env and
the running application server's database/role/account are not altered. External
provider/fetch calls remain mocked. The temporary server is stopped after verification.

**All 541 existing tests passed in 276.021 seconds.** The suite reported `OK`,
the wrapper exited with status 0, and its final check confirmed all isolated core,
verification and session tables were empty after rollback/owned-fixture cleanup.
No real OpenAI calls were made. The temporary server was stopped and its owned
cluster directory removed; verification logs were retained. The existing normal
database and administrator account were preserved.

Local ignored evidence: media/documentation_baseline.json,
media/documentation_coverage.json, media/viva-migration-results.log and
media/viva-test-results.log. These are verification artifacts rather than application
source or submitted thesis secrets. No credentials are printed in this report.

## Files created

- [VIVA_GUIDE.md](VIVA_GUIDE.md)
- [DOCUMENTATION_AUDIT.md](DOCUMENTATION_AUDIT.md)

## Files modified

- [Repository README](../../README.md): documentation entry points.
- The following 113 Python files: documentation/comments only.

- [accounts/__init__.py](../accounts/__init__.py)
- [accounts/account_management.py](../accounts/account_management.py)
- [accounts/account_views.py](../accounts/account_views.py)
- [accounts/admin.py](../accounts/admin.py)
- [accounts/apps.py](../accounts/apps.py)
- [accounts/middleware.py](../accounts/middleware.py)
- [accounts/models.py](../accounts/models.py)
- [accounts/permissions.py](../accounts/permissions.py)
- [accounts/recovery.py](../accounts/recovery.py)
- [accounts/registration.py](../accounts/registration.py)
- [accounts/selectors.py](../accounts/selectors.py)
- [accounts/serializers.py](../accounts/serializers.py)
- [accounts/test_account_management.py](../accounts/test_account_management.py)
- [accounts/test_auth.py](../accounts/test_auth.py)
- [accounts/test_registration.py](../accounts/test_registration.py)
- [accounts/tests.py](../accounts/tests.py)
- [accounts/throttles.py](../accounts/throttles.py)
- [accounts/urls.py](../accounts/urls.py)
- [accounts/views.py](../accounts/views.py)
- [chat/__init__.py](../chat/__init__.py)
- [chat/admin.py](../chat/admin.py)
- [chat/apps.py](../chat/apps.py)
- [chat/encryption.py](../chat/encryption.py)
- [chat/models.py](../chat/models.py)
- [chat/permissions.py](../chat/permissions.py)
- [chat/selectors.py](../chat/selectors.py)
- [chat/serializers.py](../chat/serializers.py)
- [chat/services.py](../chat/services.py)
- [chat/test_permissions.py](../chat/test_permissions.py)
- [chat/test_storage.py](../chat/test_storage.py)
- [chat/tests.py](../chat/tests.py)
- [chat/urls.py](../chat/urls.py)
- [chat/views.py](../chat/views.py)
- [config/__init__.py](../config/__init__.py)
- [config/asgi.py](../config/asgi.py)
- [config/settings.py](../config/settings.py)
- [config/urls.py](../config/urls.py)
- [config/wsgi.py](../config/wsgi.py)
- [knowledge/__init__.py](../knowledge/__init__.py)
- [knowledge/admin.py](../knowledge/admin.py)
- [knowledge/apps.py](../knowledge/apps.py)
- [knowledge/chunk_storage.py](../knowledge/chunk_storage.py)
- [knowledge/chunking.py](../knowledge/chunking.py)
- [knowledge/chunking_config.py](../knowledge/chunking_config.py)
- [knowledge/cleaning.py](../knowledge/cleaning.py)
- [knowledge/deletion.py](../knowledge/deletion.py)
- [knowledge/embedding_config.py](../knowledge/embedding_config.py)
- [knowledge/embeddings/__init__.py](../knowledge/embeddings/__init__.py)
- [knowledge/embeddings/common.py](../knowledge/embeddings/common.py)
- [knowledge/embeddings/openai_provider.py](../knowledge/embeddings/openai_provider.py)
- [knowledge/embeddings/service.py](../knowledge/embeddings/service.py)
- [knowledge/extraction/__init__.py](../knowledge/extraction/__init__.py)
- [knowledge/extraction/common.py](../knowledge/extraction/common.py)
- [knowledge/extraction/docx.py](../knowledge/extraction/docx.py)
- [knowledge/extraction/pdf.py](../knowledge/extraction/pdf.py)
- [knowledge/extraction/pptx.py](../knowledge/extraction/pptx.py)
- [knowledge/extraction/service.py](../knowledge/extraction/service.py)
- [knowledge/extraction/web.py](../knowledge/extraction/web.py)
- [knowledge/ingestion.py](../knowledge/ingestion.py)
- [knowledge/ingestion_config.py](../knowledge/ingestion_config.py)
- [knowledge/ingestion_lock.py](../knowledge/ingestion_lock.py)
- [knowledge/management/__init__.py](../knowledge/management/__init__.py)
- [knowledge/management/commands/__init__.py](../knowledge/management/commands/__init__.py)
- [knowledge/management/commands/process_ingestion_queue.py](../knowledge/management/commands/process_ingestion_queue.py)
- [knowledge/management/commands/process_pending_deletions.py](../knowledge/management/commands/process_pending_deletions.py)
- [knowledge/models.py](../knowledge/models.py)
- [knowledge/serializers.py](../knowledge/serializers.py)
- [knowledge/services.py](../knowledge/services.py)
- [knowledge/test_chunking.py](../knowledge/test_chunking.py)
- [knowledge/test_deletion.py](../knowledge/test_deletion.py)
- [knowledge/test_embeddings.py](../knowledge/test_embeddings.py)
- [knowledge/test_extraction.py](../knowledge/test_extraction.py)
- [knowledge/test_ingestion.py](../knowledge/test_ingestion.py)
- [knowledge/test_uploads.py](../knowledge/test_uploads.py)
- [knowledge/test_usage.py](../knowledge/test_usage.py)
- [knowledge/tests.py](../knowledge/tests.py)
- [knowledge/upload_handlers.py](../knowledge/upload_handlers.py)
- [knowledge/urls.py](../knowledge/urls.py)
- [knowledge/usage.py](../knowledge/usage.py)
- [knowledge/validation.py](../knowledge/validation.py)
- [knowledge/views.py](../knowledge/views.py)
- [manage.py](../manage.py)
- [qa/__init__.py](../qa/__init__.py)
- [qa/admin.py](../qa/admin.py)
- [qa/answers.py](../qa/answers.py)
- [qa/apps.py](../qa/apps.py)
- [qa/context.py](../qa/context.py)
- [qa/context_config.py](../qa/context_config.py)
- [qa/fallback/__init__.py](../qa/fallback/__init__.py)
- [qa/fallback/common.py](../qa/fallback/common.py)
- [qa/fallback/openai_provider.py](../qa/fallback/openai_provider.py)
- [qa/fallback/prompts.py](../qa/fallback/prompts.py)
- [qa/fallback/service.py](../qa/fallback/service.py)
- [qa/generation/__init__.py](../qa/generation/__init__.py)
- [qa/generation/common.py](../qa/generation/common.py)
- [qa/generation/openai_provider.py](../qa/generation/openai_provider.py)
- [qa/generation/prompts.py](../qa/generation/prompts.py)
- [qa/generation/service.py](../qa/generation/service.py)
- [qa/generation_config.py](../qa/generation_config.py)
- [qa/models.py](../qa/models.py)
- [qa/multiturn.py](../qa/multiturn.py)
- [qa/retrieval.py](../qa/retrieval.py)
- [qa/retrieval_config.py](../qa/retrieval_config.py)
- [qa/routing.py](../qa/routing.py)
- [qa/routing_config.py](../qa/routing_config.py)
- [qa/test_fallback.py](../qa/test_fallback.py)
- [qa/test_generation.py](../qa/test_generation.py)
- [qa/test_multiturn.py](../qa/test_multiturn.py)
- [qa/test_retrieval.py](../qa/test_retrieval.py)
- [qa/test_routing.py](../qa/test_routing.py)
- [qa/tests.py](../qa/tests.py)
- [qa/views.py](../qa/views.py)
- [verify_models.py](../verify_models.py)

## Scope and remaining limits

The audit improves explanation, not formal RAG accuracy, production deployment or
new product features. Thresholds and chunk/context settings remain provisional. Citation
checks verify provenance rather than semantic entailment. Encryption does not replace
owner authorization or protect against compromise of the running backend/key. Cleanup
is recoverable across storage/SQL rather than a distributed transaction. A final QA HTTP
API and frontend integration are still separate approved work.

STOP after this audit. Do not start the frontend without explicit user approval.
