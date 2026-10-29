import { useContext } from 'react';
import { AuthContext } from '../context/auth-context';
/** Read AuthProvider's verified status/user and refreshIdentity action; requires its ancestor provider. */
export const useAuth = () => useContext(AuthContext);
