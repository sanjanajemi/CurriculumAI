/** Web Crypto runs in an isolated worker; the queue checks one file at a time.
 * File buffers are released when the worker terminates, keeping the UI responsive.
 * Receive one File and post {hash} or {error: true}, without returning its contents.
 * hashSourceFile owns termination/cancellation; the digest is advisory until Django recomputes it.
 */
globalThis.onmessage = async ({ data: file }) => {
  try {
    const digest = await globalThis.crypto.subtle.digest('SHA-256', await file.arrayBuffer());
    const hash = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
    globalThis.postMessage({ hash });
  } catch {
    globalThis.postMessage({ error: true });
  }
};
