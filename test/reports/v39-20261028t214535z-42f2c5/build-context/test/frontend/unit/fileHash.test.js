/** Native SHA-256 worker and cancellation checks; no backend/network is contacted. */
import test, { afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { createHash, webcrypto } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';
import { hashSourceFile } from '../../../frontend/src/utils/fileHash.js';

const originalWorker = globalThis.Worker;
afterEach(() => { globalThis.Worker = originalWorker; });

test('worker uses binary SHA-256 independently of the filename', async () => {
  const source = await readFile(new URL('../../../frontend/src/workers/fileHash.worker.js', import.meta.url), 'utf8');
  let output;
  const context = { crypto: webcrypto, Uint8Array, postMessage: (value) => { output = value; } };
  runInNewContext(source, context);
  for (const name of ['same.pdf', 'renamed.pptx']) {
    const bytes = 'identical binary fixture';
    await context.onmessage({ data: { name, arrayBuffer: () => new Blob([bytes]).arrayBuffer() } });
    assert.equal(output.hash, createHash('sha256').update(bytes).digest('hex'));
  }
  await context.onmessage({ data: { arrayBuffer: () => { throw new Error('private file detail'); } } });
  assert.equal(output.error, true);
  assert.equal(output.hash, undefined);
});

test('hash adapter sends File to a module worker and terminates after success', async () => {
  let worker;
  globalThis.Worker = class {
    constructor(url, options) { worker = this; this.url = url; this.options = options; }
    postMessage(file) { this.file = file; }
    terminate() { this.terminated = true; }
  };
  const file = new Blob(['fixture']);
  const result = hashSourceFile(file);
  assert.equal(worker.options.type, 'module');
  assert.equal(worker.file, file);
  worker.onmessage({ data: { hash: 'a'.repeat(64) } });
  assert.equal(await result, 'a'.repeat(64));
  assert.equal(worker.terminated, true);
});

test('cancelled or invalid worker output terminates safely without leaking details', async () => {
  let worker;
  globalThis.Worker = class {
    constructor() { worker = this; }
    postMessage() {}
    terminate() { this.terminated = true; }
  };
  const controller = new AbortController();
  const cancelled = hashSourceFile(new Blob(['fixture']), controller.signal);
  controller.abort();
  await assert.rejects(cancelled, { name: 'AbortError' });
  assert.equal(worker.terminated, true);
  const invalid = hashSourceFile(new Blob(['fixture']));
  worker.onmessage({ data: { error: 'private detail' } });
  await assert.rejects(invalid, /Select the file again/);
  assert.equal(worker.terminated, true);
});
