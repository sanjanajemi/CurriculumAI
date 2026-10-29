import { useContext } from 'react';
import { RegistrationContext } from '../context/registration-context';
/** Read temporary email/stage/resend progress and its setters; this context is not verification proof. */
export const useRegistration = () => useContext(RegistrationContext);
