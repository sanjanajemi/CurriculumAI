/** Owner settings use the same cookie/CSRF transport; proofs stay in memory only. */
import { apiRequest } from './client';

const account = '/api/auth/account/';
/** Read the session owner's account, including password-change/deletion timing, with optional cancellation. */
export const getAccount = (signal) => apiRequest(account, { signal });
/** Establish server-held current-password proof before either email-change operation can proceed. */
export const confirmEmailPassword = (current_password) => apiRequest(`${account}email/confirm-password/`, { method: 'POST', body: { current_password } });
/** Request a code for the replacement mailbox; resolve the server's cooldown/expiry receipt. */
export const requestEmailCode = (email) => apiRequest(`${account}email/request-code/`, { method: 'POST', body: { email } });
/** Consume the new-mailbox code and resolve the updated account for AccountLayout.receive. */
export const verifyEmail = (code) => apiRequest(`${account}email/verify/`, { method: 'POST', body: { code } });
/** Submit current/new/matching passwords; resolve the receipt containing updated account state. */
export const changePassword = (current_password, password, password_confirm) => apiRequest(`${account}password/`, { method: 'POST', body: { current_password, password, password_confirm } });
/** Cancel pending account deletion if Django's grace window permits; resolve the restored account. */
export const undoAccountDeletion = () => apiRequest(`${account}undo-delete/`, { method: 'POST', body: {} });
