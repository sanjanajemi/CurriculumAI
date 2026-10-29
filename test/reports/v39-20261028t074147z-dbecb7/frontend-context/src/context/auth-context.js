import { createContext } from 'react';
/** Shared context identity kept separate from AuthProvider for React refresh-compatible exports. */
export const AuthContext = createContext(null);
