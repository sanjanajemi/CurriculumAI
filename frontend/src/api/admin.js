/** Privacy-limited administrator account endpoints; never request chat data. */
import { apiRequest } from './client';
import { paginated } from './pagination';
export const listUsers = (page = 1, signal) => apiRequest(`/api/auth/admin/users/?page=${page}`, { signal }).then(paginated);
export const getProfile = (signal) => apiRequest('/api/auth/admin/profile/', { signal });
export const updateProfile = (body) => apiRequest('/api/auth/admin/profile/', { method: 'PATCH', body });
export const changeAdminPassword = (body) => apiRequest('/api/auth/admin/password/', { method: 'POST', body });
