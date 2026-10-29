/** Safe owner-account feedback and display-only conversions of server timestamps. */
/** Turn account-state conflicts into recovery guidance; other messages are already sanitized ApiError text. */
export function accountError(error) {
  return error.status === 409 ? 'The account state changed. Confirm your password again or undo pending deletion before continuing.' : error.message;
}

/**
 * Translate an API deadline/server_time interval to a browser-local display deadline.
 * @returns {number} Epoch milliseconds, or zero for invalid input; never extends server authorization.
 */
export function localDeadline(value, serverTime) {
  const interval = Date.parse(value) - Date.parse(serverTime);
  return Number.isFinite(interval) ? Date.now() + Math.max(0, interval) : 0;
}

/** Format a server password-change timestamp in the viewer's timezone; do not infer missing history. */
export function passwordDate(value) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Not available';
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}
