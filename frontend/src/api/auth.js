/** Exact accounts API contracts. The browser retains Django's HttpOnly session cookie. */
import { apiRequest } from './client.js';

const post = (path, body) => apiRequest(`/api/auth/${path}/`, { method: 'POST', body });
export const getIdentity = () => apiRequest('/api/auth/me/');
export const login = (email, password) => post('login', { email, password });
export const logout = () => post('logout');
export const requestCode = (email) => post('register/request-code', { email });
export const verifyCode = (email, code) => post('register/verify-code', { email, code });
export const completeRegistration = (email, password, password_confirm) => post('register/complete', { email, password, password_confirm });
export const requestPasswordReset = (email) => post('password-reset/request', { email });
// Reset proof stays in the JSON body; GET URLs would expose it to access logging.
export const validateResetLink = ({ uid, token }, signal) => apiRequest('/api/auth/password-reset/validate/', { method: 'POST', body: { uid, token }, signal });
export const resetPassword = (credentials, password, password_confirm) => post('password-reset/confirm', { ...credentials, password, password_confirm });
