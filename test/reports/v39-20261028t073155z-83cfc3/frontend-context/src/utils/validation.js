/** Early form feedback only; Django enforces identity and full password policy. */
// Match the backend's initial 60-second resend cooldown; Retry-After overrides it.
export const RESEND_COOLDOWN_SECONDS = 60;

/** Return early email shape/length feedback as a field map; normalization/uniqueness are server decisions. */
export function emailErrors(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) && email.trim().length <= 254
    ? {} : { email: 'Enter a valid email address.' };
}

/** Check local length/matching only and return a field map; never claim full Django policy acceptance. */
export function passwordErrors(password, confirmation) {
  const errors = {};
  if (password.length < 8) errors.password = 'Use at least 8 characters.';
  if (password.length > 1024) errors.password = 'Use no more than 1024 characters.';
  if (password !== confirmation || !confirmation) errors.password_confirm = 'The passwords must match.';
  return errors; // Django owns all remaining password-policy validation.
}

export const homeFor = (user) => user?.role === 'admin' ? '/admin' : '/chat';
