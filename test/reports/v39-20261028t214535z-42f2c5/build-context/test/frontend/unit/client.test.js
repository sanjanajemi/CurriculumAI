/** Transport tests use synthetic responses only; no accounts, email or external AI calls are made. */
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { apiRequest, ApiError, retryAfterSeconds } from '../../../frontend/src/api/client.js';
import { adminError } from '../../../frontend/src/utils/admin.js';

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

test('only the allowlisted duplicate code becomes specific safe upload feedback', async () => {
  globalThis.fetch = async () => json({ code: 'DUPLICATE_SOURCE', detail: 'private arbitrary detail' }, 409);
  await assert.rejects(apiRequest('/api/knowledge/sources/upload/'), (error) => {
    assert.equal(error.code, 'DUPLICATE_SOURCE');
    assert.equal(adminError(error), 'This file has already been uploaded.');
    assert.ok(!error.message.includes('private'));
    return true;
  });
  globalThis.fetch = async () => json({ code: 'private_internal_error' }, 409);
  await assert.rejects(apiRequest('/api/knowledge/sources/upload/'), (error) => error.code === null);
});

test('each mutation bootstraps a fresh CSRF token and includes browser credentials', async () => {
  const calls = [];
  let token = 0;
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return url.endsWith('/csrf/') ? json({ csrfToken: `synthetic-${++token}` }) : json({ detail: 'ok' });
  };
  await apiRequest('/api/auth/login/', { method: 'POST', body: { email: 'example@example.com', password: 'synthetic-only' } });
  await apiRequest('/api/auth/logout/', { method: 'POST' });
  assert.equal(calls.length, 4);
  assert.ok(calls.every(({ options }) => options.credentials === 'include' && options.cache === 'no-store'));
  assert.equal(calls[1].options.headers['X-CSRFToken'], 'synthetic-1');
  assert.equal(calls[3].options.headers['X-CSRFToken'], 'synthetic-2');
  assert.equal(calls[1].options.redirect, 'error');
});

test('GET identity includes cookies without unnecessary CSRF mutation setup', async () => {
  let count = 0;
  globalThis.fetch = async (_url, options) => { count++; assert.equal(options.credentials, 'include'); return json({ id: 1, role: 'student', email: 'example@example.com' }); };
  assert.equal((await apiRequest('/api/auth/me/')).role, 'student');
  assert.equal(count, 1);
});

test('a failed CSRF bootstrap prevents mutation entirely', async () => {
  let count = 0;
  globalThis.fetch = async () => { count++; return json({ debug: 'internal detail' }, 503); };
  await assert.rejects(apiRequest('/api/auth/login/', { method: 'POST' }), ApiError);
  assert.equal(count, 1);
});

test('a missing CSRF token prevents mutation', async () => {
  globalThis.fetch = async () => json({});
  await assert.rejects(apiRequest('/api/auth/logout/', { method: 'POST' }), ApiError);
});

test('server error bodies and network exception details never become UI messages', async () => {
  globalThis.fetch = async () => json({ detail: 'database password, stack trace, provider error' }, 500);
  await assert.rejects(apiRequest('/api/auth/me/'), (error) => error instanceof ApiError && !/database|password|stack|provider/.test(error.message));
  globalThis.fetch = async () => { throw new Error('private network exception'); };
  await assert.rejects(apiRequest('/api/auth/me/'), (error) => !error.message.includes('private'));
});

test('password policy field errors are preserved while unknown fields and details are discarded', async () => {
  globalThis.fetch = async () => json({ password: ['This password is too common.'], debug: 'internal', detail: 'internal' }, 400);
  await assert.rejects(apiRequest('/api/auth/me/'), (error) => {
    assert.deepEqual(error.fields, { password: 'This password is too common.' });
    assert.ok(!error.message.includes('internal'));
    return true;
  });
});

test('throttling preserves Retry-After including HTTP dates', async () => {
  globalThis.fetch = async () => json({ detail: 'rate limited' }, 429, { 'Retry-After': '83' });
  await assert.rejects(apiRequest('/api/auth/me/'), (error) => error.retryAfter === 83);
  assert.equal(retryAfterSeconds('Thu, 08 Oct 2026 12:00:30 GMT', Date.parse('2026-10-08T12:00:00Z')), 30);
  assert.equal(retryAfterSeconds('invalid'), null);
});

test('204 logout is accepted; malformed success bodies are controlled errors', async () => {
  globalThis.fetch = async (url) => url.endsWith('/csrf/') ? json({ csrfToken: 'synthetic' }) : new Response(null, { status: 204 });
  assert.equal(await apiRequest('/api/auth/logout/', { method: 'POST' }), null);
  globalThis.fetch = async () => new Response('<html>debug</html>', { status: 200 });
  await assert.rejects(apiRequest('/api/auth/me/'), ApiError);
});

test('mutations are not automatically retried after failure', async () => {
  let mutations = 0;
  globalThis.fetch = async (url) => { if (url.endsWith('/csrf/')) return json({ csrfToken: 'synthetic' }); mutations++; return json({}, 503); };
  await assert.rejects(apiRequest('/api/auth/login/', { method: 'POST' }), ApiError);
  assert.equal(mutations, 1);
});

test('multipart uses the existing credential/CSRF transport and lets the browser set boundaries', async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return url.endsWith('/csrf/') ? json({ csrfToken: 'synthetic-upload' }) : json({ status: 'QUEUED' }, 201); };
  const body = new FormData(); body.append('file', new Blob(['synthetic PDF fixture']), 'notes.pdf');
  await apiRequest('/api/knowledge/sources/upload/', { method: 'POST', body });
  assert.equal(calls[1].options.body, body);
  assert.equal(calls[1].options.headers['Content-Type'], undefined);
  assert.equal(calls[1].options.headers['X-CSRFToken'], 'synthetic-upload');
  assert.equal(calls[1].options.credentials, 'include');
});

test('timeout and explicit cancellation return safe errors without replaying requests', async () => {
  let calls = 0;
  globalThis.fetch = async (_url, { signal }) => {
    calls++;
    return new Promise((_resolve, reject) => {
      if (signal.aborted) reject(new Error('private abort details'));
      else signal.addEventListener('abort', () => reject(new Error('private timeout details')), { once: true });
    });
  };
  await assert.rejects(apiRequest('/api/auth/me/', { timeoutMs: 5 }), (error) => error instanceof ApiError && !/private/.test(error.message));
  const controller = new AbortController(); controller.abort();
  await assert.rejects(apiRequest('/api/auth/me/', { signal: controller.signal }), ApiError);
  assert.equal(calls, 2);
});
