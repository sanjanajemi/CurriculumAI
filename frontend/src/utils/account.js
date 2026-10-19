/** Safe owner-account feedback and display-only conversions of server timestamps. */
export function accountError(error) {
  return error.status === 409 ? 'The account state changed. Confirm your password again or undo pending deletion before continuing.' : error.message;
}

/** Translate a server remaining interval to the browser clock for display only. */
export function localDeadline(value, serverTime) {
  const interval = Date.parse(value) - Date.parse(serverTime);
  return Number.isFinite(interval) ? Date.now() + Math.max(0, interval) : 0;
}

export function passwordDate(value) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Not available';
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}
