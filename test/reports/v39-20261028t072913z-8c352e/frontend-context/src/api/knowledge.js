/** Administrator source contracts; ingestion remains entirely backend-owned. */
import { apiRequest, ApiError } from './client';
import { paginated } from './pagination';

const root = '/api/knowledge/sources/';
/** Read a validated admin source page with status, stage and aggregate usage; no private file paths. */
export const listSources = (page = 1, signal) => apiRequest(`${root}?page=${page}`, { signal }).then(paginated);
/** Read fresh source metadata for the detail dialog; the optional signal cancels stale polling reads. */
export const getSource = (id, signal) => apiRequest(`${root}${encodeURIComponent(id)}/`, { signal });
/**
 * Submit only retry/delete/undo-delete actions; throw synchronously for unsupported action names.
 * Django owns status eligibility and undo timing; callers refresh their list/detail after settlement.
 */
export const sourceAction = (id, action, signal) => {
  if (!['retry', 'delete', 'undo-delete'].includes(action)) throw new Error('Unsupported source action.');
  return apiRequest(`${root}${encodeURIComponent(id)}/${action}/`, { method: 'POST', body: {}, signal });
};
/** Register {source_url, title?} as a queued source; the browser neither fetches nor ingests the website. */
export const registerWebsite = (body, signal) => apiRequest(`${root}website/`, { method: 'POST', body, signal });
/** Submit one File; resolve only after the response confirms a QUEUED source.
 * Acceptance starts backend-owned ingestion, not successful indexing.
 * @param {File} file A single selected document, sent in multipart field 'file'.
 * @param {AbortSignal} [signal] Cancels the browser wait, not already accepted server work.
 * @returns {Promise<object>} Accepted source metadata; malformed success rejects with safe ApiError.
 */
export function uploadSource(file, signal) {
  const body = new FormData();
  body.append('file', file, file.name);
  // Large files can take longer than small JSON calls. This is a transfer
  // timeout, not a promise about backend processing time.
  return apiRequest(`${root}upload/`, { method: 'POST', body, signal, timeoutMs: 300000 }).then((source) => {
    // A malformed success must not clear the queue or claim source creation.
    if (typeof source.id !== 'string' || !source.id || source.status !== 'QUEUED'
        || !['PDF', 'PPTX', 'DOCX'].includes(source.source_type)) {
      throw new ApiError('Submission wasn’t confirmed. Check the source list before retrying.');
    }
    return source;
  });
}
