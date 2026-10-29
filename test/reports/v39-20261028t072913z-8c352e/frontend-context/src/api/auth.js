/** Exact accounts API contracts. The browser retains Django's HttpOnly session cookie. */
import { apiRequest } from './client.js';

const post = (path, body) => apiRequest(`/api/auth/${path}/`, { method: 'POST', body });
/** Resolve the session identity; AuthProvider interprets 401/403 as guest and validates the role/shape. */
export const getIdentity = () => apiRequest('/api/auth/me/');
/** Submit email/password for a session receipt; callers must refresh /me before trusting client identity. */
export const login = (email, password) => post('login', { email, password });
/** Invalidate the backend session; route/workspace callers decide when to refresh identity and clear UI. */
export const logout = () => post('logout');
/** Request a registration code; the generic receipt does not confirm whether an account exists. */
export const requestCode = (email) => post('register/request-code', { email });
/** Verify registration proof for this browser session without creating an account. */
export const verifyCode = (email, code) => post('register/verify-code', { email, code });
/** Consume the verified session grant to create/sign in the user; retain no passwords in this adapter. */
export const completeRegistration = (email, password, password_confirm) => post('register/complete', { email, password, password_confirm });
/** Request recovery email and resolve the same privacy-preserving acknowledgement for unknown accounts. */
export const requestPasswordReset = (email) => post('password-reset/request', { email });
/** Validate {uid, token} proof in a cancellable POST body, avoiding proof in API URLs/access logs. */
export const validateResetLink = ({ uid, token }, signal) => apiRequest('/api/auth/password-reset/validate/', { method: 'POST', body: { uid, token }, signal });
/** Consume reset proof with matching passwords; callers handle completion and the invalidated session. */
export const resetPassword = (credentials, password, password_confirm) => post('password-reset/confirm', { ...credentials, password, password_confirm });
