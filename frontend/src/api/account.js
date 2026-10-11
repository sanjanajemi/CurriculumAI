/** Owner settings use the same cookie/CSRF transport; proofs stay in memory only. */
import { apiRequest } from './client';

const account = '/api/auth/account/';
export const getAccount = (signal) => apiRequest(account, { signal });
export const confirmEmailPassword = (current_password) => apiRequest(`${account}email/confirm-password/`, { method: 'POST', body: { current_password } });
export const requestEmailCode = (email) => apiRequest(`${account}email/request-code/`, { method: 'POST', body: { email } });
export const verifyEmail = (code) => apiRequest(`${account}email/verify/`, { method: 'POST', body: { code } });
export const changePassword = (current_password, password, password_confirm) => apiRequest(`${account}password/`, { method: 'POST', body: { current_password, password, password_confirm } });
export const undoAccountDeletion = () => apiRequest(`${account}undo-delete/`, { method: 'POST', body: {} });
