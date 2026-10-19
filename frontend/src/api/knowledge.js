/** Administrator source contracts; ingestion remains entirely backend-owned. */
import { apiRequest, ApiError } from './client';
import { paginated } from './pagination';

const root = '/api/knowledge/sources/';
export const listSources = (page = 1, signal) => apiRequest(`${root}?page=${page}`, { signal }).then(paginated);
export const getSource = (id, signal) => apiRequest(`${root}${encodeURIComponent(id)}/`, { signal });
export const sourceAction = (id, action, signal) => {
  if (!['retry', 'delete', 'undo-delete'].includes(action)) throw new Error('Unsupported source action.');
  return apiRequest(`${root}${encodeURIComponent(id)}/${action}/`, { method: 'POST', body: {}, signal });
};
export const registerWebsite = (body, signal) => apiRequest(`${root}website/`, { method: 'POST', body, signal });
/** Submit one File; resolve only after the response confirms a QUEUED source.
 * Acceptance starts backend-owned ingestion, not successful indexing.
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
