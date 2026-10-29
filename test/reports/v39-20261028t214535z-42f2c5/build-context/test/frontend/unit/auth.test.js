/** Password-recovery transport uses synthetic proofs and mocked fetch, never real credentials. */
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { validateResetLink, resetPassword } from '../../../frontend/src/api/auth.js';

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

test('reset validation and completion send proof only in CSRF-protected JSON bodies', async () => {
  const calls = [];
  const proof = { uid: 'synthetic-account', token: 'synthetic-reset-proof' };
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify(url.endsWith('/csrf/')
      ? { csrfToken: 'synthetic-csrf' } : { detail: 'ok' }),
    { headers: { 'Content-Type': 'application/json' } });
  };
  await validateResetLink(proof);
  await resetPassword(proof, 'synthetic-password', 'synthetic-password');
  const mutations = calls.filter(({ options }) => options.method === 'POST');
  assert.deepEqual(mutations.map(({ url }) => url), [
    '/api/auth/password-reset/validate/', '/api/auth/password-reset/confirm/',
  ]);
  for (const { url, options } of mutations) {
    assert.ok(!url.includes(proof.token) && !url.includes('?') && !url.includes('#'));
    assert.equal(options.credentials, 'include');
    assert.equal(options.headers['X-CSRFToken'], 'synthetic-csrf');
    assert.equal(JSON.parse(options.body).token, proof.token);
    assert.equal(JSON.parse(options.body).uid, proof.uid);
  }
});
