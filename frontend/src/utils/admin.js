/** Presentation policy shared by admin views; backend permissions/validation are authoritative. */
export const MAX_SOURCE_BYTES = 200 * 1000 * 1000;
// Delay after a successful active-page read; inactive sources do not keep polling.
export const SOURCE_POLL_MS = 2000;
export const SOURCE_STATUS = { QUEUED: 'Queued', PROCESSING: 'Processing', INDEXED: 'Indexed', FAILED: 'Failed', PENDING_DELETION: 'Pending deletion' };
export const PROCESSING_STAGES = [
  ['FILE_VALIDATION', 'File validation'], ['FILE_STORAGE', 'File storage'],
  ['TEXT_EXTRACTION', 'Text extraction'], ['CLEANING', 'Cleaning'],
  ['CHUNKING', 'Chunking'], ['METADATA_ATTACHMENT', 'Metadata attachment'],
  ['EMBEDDING_GENERATION', 'Embedding generation'], ['VECTOR_INDEXING', 'Vector indexing'],
  ['FINAL_VERIFICATION', 'Final verification'],
];
export const stageLabel = (stage) => PROCESSING_STAGES.find(([key]) => key === stage)?.[1] ?? '';
export const sourceName = (source) => source.title || source.original_filename || source.source_url || 'Untitled source';
/** Keep polling only if the loaded page has active sources; this does not inspect other pagination pages. */
export const needsSourceRefresh = (data) => data?.results?.some((source) => ['QUEUED', 'PROCESSING', 'PENDING_DELETION'].includes(source.status)) ?? false;
/** Return a metadata-only selection error or empty string; Django still verifies bytes/signatures/archive safety. */
export function validateSourceFile(file) {
  if (!/\.(pdf|pptx|docx)$/i.test(file.name)) return 'Choose a PDF, PPTX or DOCX file.';
  if (file.size > MAX_SOURCE_BYTES) return 'Each file must be 200 MB or smaller.';
  if (file.size === 0) return 'This file is empty.';
  return '';
}
/** Check URL shape for feedback; DNS, redirects and SSRF checks belong to Django. */
export function websiteError(value) {
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password || value.length > 2048) throw new Error();
    return '';
  } catch { return 'Enter a complete public HTTP or HTTPS website URL.'; }
}
/** Never create a new grace period locally; expiry is anchored to the API deadline. */
export function undoSeconds(source, now = Date.now()) {
  const deadline = Date.parse(source.delete_after);
  return source.status === 'PENDING_DELETION' && source.undo_available && Number.isFinite(deadline)
    ? Math.max(0, Math.ceil((deadline - now) / 1000)) : 0;
}
/** Map sanitized API status/conflict codes to admin guidance without displaying raw provider/server details. */
export function adminError(error, fallback = 'This action couldn’t be completed. Please try again.') {
  if (error.status === 409 && error.code === 'DUPLICATE_SOURCE') return 'This file has already been uploaded.';
  if (error.status === 403 || error.status === 401) return 'Administrator access could not be verified. Refresh your session and try again.';
  if (error.status === 429) return error.message;
  if (error.status === 413) return 'Each file must be 200 MB or smaller.';
  if (error.status === 404) return 'This source is no longer available. Refresh the list.';
  if (error.status === 409) return 'The source state has changed or the undo window has ended. Refresh and try again.';
  return fallback;
}
/** Pagination links supply only a page number; never forward cookies to a returned host. */
export function pageFromLink(link) {
  try { const page = Number(new URL(link, 'http://localhost').searchParams.get('page')); return Number.isSafeInteger(page) && page > 0 ? page : null; }
  catch { return null; }
}
