/** Pure presentation boundaries; no files are read and no backend is contacted. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAX_SOURCE_BYTES, validateSourceFile, websiteError, undoSeconds, needsSourceRefresh, pageFromLink, stageLabel, adminError } from '../../../frontend/src/utils/admin.js';

test('metadata-only document validation accepts the supported formats at the size boundary', () => {
  assert.equal(MAX_SOURCE_BYTES, 200_000_000);
  for (const name of ['notes.pdf', 'slides.PPTX', 'exercise.docx']) {
    for (const size of [150_000_000, MAX_SOURCE_BYTES - 1, MAX_SOURCE_BYTES]) assert.equal(validateSourceFile({ name, size }), '');
    assert.match(validateSourceFile({ name, size: MAX_SOURCE_BYTES + 1 }), /200 MB/);
    assert.match(validateSourceFile({ name, size: 209_715_200 }), /200 MB/);
  }
  assert.match(adminError({ status: 413 }), /200 MB/);
  assert.match(validateSourceFile({ name: 'notes.txt', size: 12 }), /PDF/);
  assert.match(validateSourceFile({ name: 'empty.pdf', size: 0 }), /empty/);
});
test('website syntax validation rejects credentials and unsupported schemes, leaving address safety to Django', () => {
  assert.equal(websiteError('https://example.edu/programming'), '');
  for (const url of ['bad', 'file:///etc/passwd', 'https://user:pass@example.edu', 'javascript:alert(1)']) assert.ok(websiteError(url));
});
test('undo uses backend eligibility and deadline, never a restarted client grace period', () => {
  const now = Date.parse('2026-10-08T12:00:00Z');
  const source = { status: 'PENDING_DELETION', undo_available: true, delete_after: new Date(now + 47000).toISOString() };
  assert.equal(undoSeconds(source, now), 47);
  assert.equal(undoSeconds(source, now + 47000), 0);
  assert.equal(undoSeconds({ ...source, undo_available: false }, now), 0);
  assert.equal(undoSeconds({ ...source, delete_after: 'bad' }, now), 0);
  assert.equal(undoSeconds({ ...source, status: 'INDEXED' }, now), 0);
});
test('poll only live lifecycle states and derive pagination without trusting link origin', () => {
  for (const status of ['QUEUED', 'PROCESSING', 'PENDING_DELETION']) assert.ok(needsSourceRefresh({ results: [{ status }] }));
  assert.equal(needsSourceRefresh({ results: [{ status: 'INDEXED' }, { status: 'FAILED' }] }), false);
  assert.equal(pageFromLink('https://untrusted.example/?page=3'), 3);
  assert.equal(pageFromLink('?page=-1'), null);
  assert.equal(stageLabel('EMBEDDING_GENERATION'), 'Embedding generation');
});
