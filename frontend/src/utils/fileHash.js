/** Resolve one File's SHA-256 digest in a worker, terminating it on completion/abort.
 * This prevents duplicate selections; the backend recomputes the authoritative hash.
 * @param {File} file Binary content to hash; its name does not influence identity.
 * @param {AbortSignal} [signal] Cancels hashing and releases the worker's File/buffer references.
 * @returns {Promise<string>} Lowercase digest; rejects with AbortError or safe worker/output failure.
 */
export function hashSourceFile(file, signal) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('../workers/fileHash.worker.js', import.meta.url), { type: 'module' });
    const finish = (error, hash) => {
      signal?.removeEventListener('abort', abort);
      worker.terminate();
      if (error) reject(error); else resolve(hash);
    };
    const abort = () => finish(new DOMException('Hashing cancelled.', 'AbortError'));
    if (signal?.aborted) { abort(); return; }
    signal?.addEventListener('abort', abort, { once: true });
    worker.onmessage = ({ data }) => {
      if (typeof data.hash === 'string' && /^[0-9a-f]{64}$/.test(data.hash)) finish(null, data.hash);
      else finish(new Error('File checking could not be completed. Select the file again.'));
    };
    worker.onerror = () => finish(new Error('File checking could not be completed. Select the file again.'));
    worker.postMessage(file);
  });
}
