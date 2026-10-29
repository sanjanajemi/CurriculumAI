/** Contract/presentation tests use synthetic text and never contact Django or OpenAI. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ApiError, apiRequest } from '../../../frontend/src/api/client.js';
import { answerBody, answerNotice, byteLength, citationMarker, FALLBACK_NOTICES, guestHistory, historyMessage, mergeById, nextPage, questionError } from '../../../frontend/src/utils/chat.js';

test('question validation uses the backend UTF-8 budget and preserves programming text', () => {
  assert.equal(questionError('val x = "λ"\n  println(x)'), '');
  assert.equal(questionError('x'.repeat(8191)), '');
  assert.ok(questionError('λ'.repeat(4096)));
  assert.ok(questionError(' \n '));
  assert.equal(byteLength('λ'), 2);
});
test('stored roles are normalized separately from guest roles', () => {
  assert.equal(historyMessage({ role: 'STUDENT', content: 'question' }).role, 'user');
  assert.equal(historyMessage({ role: 'ASSISTANT', content: 'answer' }).role, 'assistant');
  assert.throws(() => historyMessage({ role: 'SYSTEM', content: 'untrusted' }));
});
test('pagination extracts a page number without following arbitrary URLs', () => {
  assert.equal(nextPage('http://backend.example/api/chat/conversations/?page=2'), 2);
  assert.equal(nextPage('/api/chat/conversations/?page=0'), null);
  assert.equal(nextPage('bad'), null);
  assert.equal(nextPage(null), null);
});
test('overlapping pages merge by id without losing order', () => {
  assert.deepEqual(mergeById([{ id: 1 }, { id: 2, title: 'old' }], [{ id: 2, title: 'new' }, { id: 3 }]), [{ id: 1 }, { id: 2, title: 'new' }, { id: 3 }]);
});
test('guest history is a recent suffix bounded by message count and JSON bytes', () => {
  const messages = Array.from({ length: 110 }, (_, index) => ({ role: index % 2 ? 'assistant' : 'user', content: `message ${index}` }));
  const history = guestHistory(messages);
  assert.equal(history.length, 100);
  assert.equal(history[0].content, 'message 10');
  assert.ok(history.every((message) => Object.keys(message).length === 2));
  const large = guestHistory(messages.map((message) => ({ ...message, content: 'λ'.repeat(15000) })));
  assert.ok(byteLength(JSON.stringify(large)) <= 90000);
  assert.ok(large.length > 0 && large.length < 100);
});
test('fresh citation markers and stored positions retain the same identity', () => {
  assert.equal(citationMarker({ marker: '[S2]', position: 2 }), '[S2]');
  assert.equal(citationMarker({ position: 2 }), '[S2]');
});
test('all six fallback explanations remain distinct and both historical/current headers display only once', () => {
  for (const [reason, notice] of Object.entries(FALLBACK_NOTICES)) {
    for (const label of ['External AI • Tier 2', 'Tier 2 · General AI Answer']) {
      const message = { tier: 'TIER_2', fallback_reason: reason, content: `${label}\n\n${notice}\n\nThe answer.` };
      assert.equal(answerNotice(message), notice);
      assert.equal(answerBody(message), 'The answer.');
    }
  }
  assert.equal(new Set(Object.values(FALLBACK_NOTICES)).size, 6);
  assert.equal(answerBody({ tier: 'TIER_1', content: 'External AI • Tier 2' }), 'External AI • Tier 2');
});

test('technical recovery notices never claim insufficiency and unknown reasons are not displayed', () => {
  for (const reason of ['CITATION_VALIDATION_FAILURE', 'RESPONSE_VALIDATION_FAILURE', 'SOURCE_VERIFICATION_FAILURE']) {
    const notice = answerNotice({ tier: 'TIER_2', fallback_reason: reason });
    assert.ok(notice.includes('not verified against indexed course materials'));
    assert.ok(!notice.includes('Sufficient course evidence was not found'));
  }
  assert.equal(answerNotice({ tier: 'TIER_2', fallback_reason: 'PRIVATE_ERROR', notice: 'Internal details' }), '');
  assert.equal(answerNotice({ tier: 'TIER_1', fallback_reason: 'CITATION_VALIDATION_FAILURE' }), '');
});
test('failed QA retains only its numeric retry anchor, never internal response details', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ student_message_id: 42, detail: 'private API secret', traceback: 'internal' }), { status: 503 });
    await assert.rejects(apiRequest('/api/qa/answer/'), (error) => error instanceof ApiError && error.studentMessageId === 42 && !JSON.stringify(error).includes('secret'));
    globalThis.fetch = async () => new Response(JSON.stringify({ student_message_id: 'secret' }), { status: 503 });
    await assert.rejects(apiRequest('/api/qa/answer/'), (error) => error.studentMessageId === null);
  } finally { globalThis.fetch = originalFetch; }
});
