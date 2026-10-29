import { useState } from 'react';
import { RegistrationContext } from './registration-context';

const empty = { email: '', stage: 'email', resendAt: 0 };
/**
 * Share email, registration stage and resend deadline across the two registration routes.
 * progress/setProgress/clear manage React memory only; reload loses this UI progress.
 * Django's browser-bound verification grant, not this context, authorizes account creation.
 */
export default function RegistrationProvider({ children }) {
  const [progress, setProgress] = useState(empty);
  return <RegistrationContext.Provider value={{ progress, setProgress, clear: () => setProgress(empty) }}>{children}</RegistrationContext.Provider>;
}
