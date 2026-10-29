import { useEffect, useState } from 'react';

/** Display seconds until a caller-supplied local deadline; never authorise an action.
 * Callers translate server timing once. Renders do not restart the countdown.
 * @param {number} deadline Epoch milliseconds on the browser clock; zero disables ticking.
 * @returns {number} Non-negative whole seconds remaining; the interval is cleared on cleanup.
 */
export default function useCountdown(deadline) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!deadline) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [deadline]);
  return Math.max(0, Math.ceil((deadline - now) / 1000));
}
