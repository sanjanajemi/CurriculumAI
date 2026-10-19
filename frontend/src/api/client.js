/** Browser transport for the existing Django session API; no credentials are persisted here. */
export const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
export const SESSION_RECHECK_EVENT = 'curriculumai:session-recheck';

const FORM_FIELDS = new Set(['email', 'password', 'password_confirm', 'code', 'current_password', 'title', 'question', 'file', 'source_url', 'phone_number']);
const UNAVAILABLE = 'We couldn’t connect right now. Please try again shortly.';

/** Only controlled messages leave this layer; response bodies and internal exceptions are never logged. */
export class ApiError extends Error {
  constructor(message, { status = 0, fields = {}, retryAfter = null, studentMessageId = null, code = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.fields = fields;
    this.retryAfter = retryAfter;
    this.studentMessageId = studentMessageId;
    this.code = code;
  }
}

export function retryAfterSeconds(value, now = Date.now()) {
  if (!value) return null;
  const seconds = /^\d+$/.test(value) ? Number(value) : Math.ceil((Date.parse(value) - now) / 1000);
  return Number.isFinite(seconds) ? Math.max(0, seconds) : null;
}

function validationText(value) {
  const parts = Array.isArray(value) ? value : [value];
  return parts.filter((item) => typeof item === 'string').map((item) => item.slice(0, 300)).join(' ');
}

function responseError(response, data) {
  const status = response.status;
  const retryAfter = retryAfterSeconds(response.headers.get('Retry-After'));
  // Django's field validation is intentionally useful. Infrastructure/provider
  // bodies are discarded, including HTML debug pages and unexpected JSON fields.
  const fields = {};
  if (status === 400 && data && typeof data === 'object') {
    for (const [key, value] of Object.entries(data)) {
      if (FORM_FIELDS.has(key) && validationText(value)) fields[key] = validationText(value);
    }
  }
  let message = UNAVAILABLE;
  if (status === 400) message = 'Please check your details and try again.';
  if (status === 401) message = 'The email or password is incorrect.';
  if (status === 403) message = 'Your session could not be verified. Refresh the page and try again.';
  if (status === 429) message = retryAfter
    ? `Please wait ${retryAfter} seconds before trying again.`
    : 'Too many attempts. Please wait a little before trying again.';
  // A failed QA turn may already be saved. Only its numeric retry anchor is
  // retained; provider errors and arbitrary response fields remain discarded.
  const studentMessageId = Number.isSafeInteger(data?.student_message_id) && data.student_message_id > 0
    ? data.student_message_id : null;
  // Preserve only the named upload conflict; never relay arbitrary internal codes.
  const code = status === 409 && data?.code === 'DUPLICATE_SOURCE' ? 'DUPLICATE_SOURCE' : null;
  return new ApiError(message, { status, fields, retryAfter, studentMessageId, code });
}

/** Make one cookie-authenticated request with timeout/cancellation and safe errors.
 * FormData keeps browser-generated boundaries; JSON is used for other bodies.
 */
async function transport(path, { method = 'GET', body, headers = {}, signal, timeoutMs = 20000 } = {}) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal?.aborted) controller.abort();
  signal?.addEventListener('abort', abort, { once: true });
  const timeout = setTimeout(abort, timeoutMs);
  // The browser supplies multipart boundaries. Keep uploads on the same
  // session/CSRF transport without serialising File objects or reading contents.
  const multipart = typeof FormData !== 'undefined' && body instanceof FormData;
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method, credentials: 'include', cache: 'no-store', redirect: 'error',
      referrerPolicy: 'no-referrer', signal: controller.signal,
      headers: { Accept: 'application/json', ...(body !== undefined && !multipart ? { 'Content-Type': 'application/json' } : {}), ...headers },
      ...(body !== undefined ? { body: multipart ? body : JSON.stringify(body) } : {}),
    });
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) throw responseError(response, data);
    if (response.status !== 204 && (!data || typeof data !== 'object')) throw new ApiError(UNAVAILABLE);
    return data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(UNAVAILABLE);
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener('abort', abort);
  }
}

/** Fetch a fresh CSRF token for every mutation: login and registration rotate it. Never retry a POST implicitly. */
export async function apiRequest(path, options = {}) {
  if (!path.startsWith('/api/')) throw new ApiError('Invalid API request.');
  const method = (options.method ?? 'GET').toUpperCase();
  try {
    if (['POST', 'PATCH', 'DELETE', 'PUT'].includes(method)) {
      const csrf = await transport('/api/auth/csrf/', { signal: options.signal });
      if (typeof csrf.csrfToken !== 'string' || !csrf.csrfToken) throw new ApiError(UNAVAILABLE);
      return await transport(path, { ...options, method, headers: { ...options.headers, 'X-CSRFToken': csrf.csrfToken } });
    }
    return await transport(path, { ...options, method });
  } catch (error) {
    // A denied protected request can mean the session expired without a focus
    // event. Recheck /me rather than guessing a role or replaying a mutation.
    const protectedPath = /^\/api\/(chat\/|knowledge\/|qa\/|auth\/(admin\/|account\/|logout\/))/.test(path);
    if (protectedPath && [401, 403].includes(error.status) && typeof window !== 'undefined') {
      window.dispatchEvent(new Event(SESSION_RECHECK_EVENT));
    }
    throw error;
  }
}
