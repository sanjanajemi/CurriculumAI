/** Privacy-limited administrator account endpoints; never request chat data. */
import { apiRequest } from './client';
import { paginated } from './pagination';
/** Read approved generation choices only; no API credentials are exposed to React. */
export const getModelConfiguration = (signal) => apiRequest('/api/qa/admin/model-configuration/', { signal });
/** Explicitly confirmed changes affect subsequent QA requests, not requests already running. */
export const saveModelConfiguration = (tier_1_model_id, tier_2_model_id) => apiRequest('/api/qa/admin/model-configuration/', { method: 'PATCH', body: { tier_1_model_id, tier_2_model_id, confirm: true } });
/** Read a validated DRF page of user emails/coarse statuses, not conversation or precise activity data. */
export const listUsers = (page = 1, signal) => apiRequest(`/api/auth/admin/users/?page=${page}`, { signal }).then(paginated);
/** Read the signed-in administrator's own profile; signal cancels obsolete page reads. */
export const getProfile = (signal) => apiRequest('/api/auth/admin/profile/', { signal });
/** PATCH supplied own-profile fields; permitted fields and credential-change rules are server-enforced. */
export const updateProfile = (body) => apiRequest('/api/auth/admin/profile/', { method: 'PATCH', body });
/** POST {current_password, password, password_confirm}; identity refresh is the page's responsibility. */
export const changeAdminPassword = (body) => apiRequest('/api/auth/admin/password/', { method: 'POST', body });
/** Establish the browser-bound password grant used by administrator email-change endpoints. */
export const confirmAdminEmailPassword = (current_password) => apiRequest('/api/auth/admin/email/confirm-password/', { method: 'POST', body: { current_password } });
/** Request replacement-mailbox proof and resolve server timing; no email is changed by this request. */
export const requestAdminEmailCode = (email) => apiRequest('/api/auth/admin/email/request-code/', { method: 'POST', body: { email } });
/** Consume mailbox proof to commit the email change; the page then rechecks /me. */
export const verifyAdminEmail = (code) => apiRequest('/api/auth/admin/email/verify/', { method: 'POST', body: { code } });
