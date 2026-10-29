/** Owner-scoped chat operations reuse the session/CSRF transport. React never calls an AI provider. */
import { apiRequest } from './client';
import { paginated } from './pagination';

const collection = '/api/chat/conversations/';
const detail = (id) => `${collection}${encodeURIComponent(id)}/`;
/** Fetch a validated DRF page of the authenticated owner's conversation summaries. */
export const listConversations = (page = 1, signal, archived = false) => apiRequest(`${collection}?page=${page}${archived ? '&archived=true' : ''}`, { signal }).then(paginated);
/** Create an empty saved conversation when a registered user first sends; guests do not call this. */
export const createConversation = (signal) => apiRequest(collection, { method: 'POST', body: {}, signal });
/** Read current conversation details/title; Django checks that id belongs to the session owner. */
export const getConversation = (id, signal) => apiRequest(detail(id), { signal });
/** Persist a manual title and resolve the updated summary for sidebar/active-thread reconciliation. */
export const renameConversation = (id, title) => apiRequest(detail(id), { method: 'PATCH', body: { title } });
/** Explicitly confirm permanent removal of one owned conversation and its stored messages. */
export const deleteConversation = (id) => apiRequest(detail(id), { method: 'DELETE', body: { confirm: true } });
/** Change list membership only; session/CSRF and ownership remain enforced by Django. */
export const archiveConversation = (id) => apiRequest(`${detail(id)}archive/`, { method: 'POST', body: {} });
export const restoreConversation = (id) => apiRequest(`${detail(id)}restore/`, { method: 'POST', body: {} });
/** Fetch one oldest-first message page; Django decrypts it, and useChat normalizes roles for rendering. */
export const getMessages = (id, page = 1, signal) => apiRequest(`${detail(id)}messages/?page=${page}`, { signal }).then(paginated);
/** Request account deletion with password proof/confirmation; resolve the pending account, not immediate cleanup. */
export const deleteAccount = (current_password) => apiRequest('/api/auth/account/', { method: 'DELETE', body: { confirm: true, current_password } });
/**
 * Request one complete RAG answer, allowing a longer timeout than ordinary account reads.
 * body contains question plus owned conversation/retry IDs or bounded guest_history. Resolve
 * answer/tier/notice/citations and message IDs; cancellation/timeout never automatically retries.
 */
export const answerQuestion = (body, signal) => apiRequest('/api/qa/answer/', { method: 'POST', body, signal, timeoutMs: 150000 });
