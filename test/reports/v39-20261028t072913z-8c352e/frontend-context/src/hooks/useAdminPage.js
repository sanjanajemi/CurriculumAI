import { useCallback, useEffect, useState } from 'react';
import { SOURCE_POLL_MS, adminError } from '../utils/admin';

/**
 * Load one admin list page and optionally refresh its active lifecycle states.
 * @param {Function} fetchPage Stable async (page, signal) adapter returning a DRF page.
 * @param {boolean} active Enables reads for the verified session and visible route.
 * @param {Function} [shouldPoll] Tests the loaded page only; sources on other pages are unknown.
 * @returns {object} data/error/loading plus page, setPage and refresh (invalidate current read).
 * Poll only after successful completion, pause in hidden tabs and cancel stale effects.
 * Errors stop timed polling; paging, visibility return or refresh can read again. A vanished
 * page moves back to the preceding page rather than leaving a stale empty view.
 */
export default function useAdminPage(fetchPage, active, shouldPoll) {
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState({ data: null, error: '', loading: true, page: 1 });
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    if (!active) return;
    let disposed = false; let controller; let timer; let running = false;
    const read = async () => {
      if (disposed || running || document.visibilityState === 'hidden') return;
      running = true; controller = new AbortController();
      setState((old) => ({ ...old, loading: true, error: '', ...(old.page !== page ? { data: null } : {}), page }));
      let poll = false;
      try {
        const data = await fetchPage(page, controller.signal);
        if (!disposed) { setState({ data, page, loading: false, error: '' }); poll = shouldPoll?.(data) ?? false; }
      } catch (error) {
        if (!disposed && error.status === 404 && page > 1) {
          // Cleanup can remove the last row of the last page between reads.
          // Move back instead of leaving the administrator on an invalid page.
          setPage((value) => Math.max(1, value - 1));
        } else if (!disposed) setState((old) => ({ ...old, loading: false, error: adminError(error, 'This list couldn’t be refreshed. Please try again.') }));
      } finally {
        running = false;
        // Schedule after completion, so slow requests cannot overlap. Errors do not
        // schedule retries; later navigation, visibility or manual refresh may read again.
        if (!disposed && poll && document.visibilityState !== 'hidden') timer = setTimeout(read, SOURCE_POLL_MS);
      }
    };
    const visibility = () => { clearTimeout(timer); if (document.visibilityState !== 'hidden') read(); };
    read(); document.addEventListener('visibilitychange', visibility);
    return () => { disposed = true; clearTimeout(timer); controller?.abort(); document.removeEventListener('visibilitychange', visibility); };
  }, [active, fetchPage, page, revision, shouldPoll]);
  return { ...state, page, setPage, refresh };
}
