import { useContext } from 'react';
import { RegistrationContext } from '../context/registration-context';
export const useRegistration = () => useContext(RegistrationContext);
