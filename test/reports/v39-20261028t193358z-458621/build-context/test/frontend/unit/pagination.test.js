/** Invalid successful HTTP bodies remain ordinary list errors, not React crashes. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { paginated } from '../../../frontend/src/api/pagination.js';
import { ApiError } from '../../../frontend/src/api/client.js';

test('DRF empty and populated pages preserve the server envelope', () => {
  for (const results of [[], [{ id: 'synthetic' }]]) {
    const page = { count: results.length, results, next: null, previous: null };
    assert.equal(paginated(page), page);
  }
});

test('malformed pagination fails without exposing returned data', () => {
  const valid = { count: 1, results: [{}], next: null, previous: null };
  for (const page of [null, {}, [], { ...valid, results: null }, { ...valid, results: [null] },
    { ...valid, count: -1 }, { ...valid, count: 'private-value' }, { ...valid, next: {} }]) {
    assert.throws(() => paginated(page), (error) => error instanceof ApiError && !error.message.includes('private-value'));
  }
});
