# Interrupted relocation verification

The selected backend run exposed source-relative temporary-media paths in two relocated
knowledge test modules. Three selected scenarios failed with read-only filesystem errors;
the eight selected browser scenarios passed. The subsequent full backend regression was
interrupted to correct the demonstrated test-fixture paths rather than continue a known
invalid setup. Original logs and selected-case results remain unchanged.

Only this exact disposable Compose project was stopped and removed. No normal application
service, database or volume was targeted. No external providers were called.

Correction: retain the original backend media location using settings.BASE_DIR/media,
independent of the new test source directory. No assertions or application code changed.
A separate fresh execution supplies the post-correction verification evidence.
