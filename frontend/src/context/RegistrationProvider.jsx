/** Ephemeral UI progress only. Django's browser-bound grant, not this state, authorizes account creation. */
import { useState } from 'react';
import { RegistrationContext } from './registration-context';

const empty = { email: '', stage: 'email', resendAt: 0 };
export default function RegistrationProvider({ children }) {
  const [progress, setProgress] = useState(empty);
  return <RegistrationContext.Provider value={{ progress, setProgress, clear: () => setProgress(empty) }}>{children}</RegistrationContext.Provider>;
}
