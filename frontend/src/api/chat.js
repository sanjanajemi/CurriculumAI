/** Owner-scoped chat operations reuse the session/CSRF transport. React never calls an AI provider. */
import { apiRequest } from './client';
import { paginated } from './pagination';

const collection = '/api/chat/conversations/';
const detail = (id) => `${collection}${encodeURIComponent(id)}/`;
export const listConversations = (page = 1, signal) => apiRequest(`${collection}?page=${page}`, { signal }).then(paginated);
export const createConversation = (signal) => apiRequest(collection, { method: 'POST', body: {}, signal });
export const getConversation = (id, signal) => apiRequest(detail(id), { signal });
export const renameConversation = (id, title) => apiRequest(detail(id), { method: 'PATCH', body: { title } });
export const deleteConversation = (id) => apiRequest(detail(id), { method: 'DELETE', body: { confirm: true } });
export const getMessages = (id, page = 1, signal) => apiRequest(`${detail(id)}messages/?page=${page}`, { signal }).then(paginated);
export const deleteAccount = (current_password) => apiRequest('/api/auth/account/', { method: 'DELETE', body: { confirm: true, current_password } });
// Retrieval and complete-answer generation can take longer than an account read.
// Timing out never implicitly retries a paid generation request.
export const answerQuestion = (body, signal) => apiRequest('/api/qa/answer/', { method: 'POST', body, signal, timeoutMs: 150000 });
