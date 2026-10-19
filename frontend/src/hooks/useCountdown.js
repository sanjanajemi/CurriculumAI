import { useEffect, useState } from 'react';

/** Display seconds until a caller-supplied local deadline; never authorise an action.
 * Callers translate server timing once. Renders do not restart the countdown.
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
