import { useCallback, useEffect, useRef, useState } from 'react';
import * as auth from '../api/auth';
import { ApiError, SESSION_RECHECK_EVENT } from '../api/client';
import { AuthContext } from './auth-context';

/**
 * Publish {status, user, refreshIdentity} from Django's /me response to route/workspace gates.
 * Status distinguishes checking, guest, student, administrator and unavailable verification;
 * neither local storage nor client form progress establishes a role. Focus/pageshow/visibility
 * and denied protected requests trigger revalidation. Sequence IDs ignore stale responses and
 * cleanup removes listeners; backend permissions still enforce access independently of React.
 */
export default function AuthProvider({ children }) {
  const [state, setState] = useState({ status: 'checking', user: null });
  const sequence = useRef(0);

  /**
   * @param {object} [options] background retains the current state while /me is in flight.
   * @returns {Promise<object|null>} Verified user, or null on 401/403; other failures reject
   * with safe ApiError text and mark the latest check unavailable. Only the newest request
   * updates context, preventing an older account response from replacing a newer identity.
   */
  const refreshIdentity = useCallback(async ({ background = false } = {}) => {
    const request = ++sequence.current;
    if (!background) setState({ status: 'checking', user: null });
    try {
      const user = await auth.getIdentity();
      if (!['student', 'admin'].includes(user.role) || !user.id || typeof user.email !== 'string') {
        throw new ApiError('Unable to verify your account.');
      }
      if (request === sequence.current) setState({ status: user.role === 'admin' ? 'administrator' : 'student', user });
      return user;
    } catch (error) {
      if (error.status === 401 || error.status === 403) {
        if (request === sequence.current) setState({ status: 'guest', user: null });
        return null;
      }
      if (request === sequence.current) setState({ status: 'unavailable', user: null });
      throw new ApiError('We couldn’t check your session. Please try again.');
    }
  }, []);

  useEffect(() => {
    const refresh = () => { refreshIdentity().catch(() => {}); };
    // Parallel denied reads need one identity check, not a burst of /me calls.
    let rechecking = false;
    const onDenied = () => {
      if (rechecking) return;
      rechecking = true;
      // 403 can also be a valid session with insufficient permission. Keeping
      // the mounted form until /me resolves avoids remount/refetch denial loops.
      // Any changed, lost or unavailable identity still clears/hides it below.
      refreshIdentity({ background: true }).catch(() => {}).finally(() => { rechecking = false; });
    };
    refresh();
    // Revalidate on return to the tab: another tab may have logged out or changed accounts.
    const onVisible = () => { if (document.visibilityState === 'visible') refresh(); };
    window.addEventListener('focus', refresh);
    window.addEventListener('pageshow', refresh);
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener(SESSION_RECHECK_EVENT, onDenied);
    return () => {
      sequence.current += 1;
      window.removeEventListener('focus', refresh);
      window.removeEventListener('pageshow', refresh);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener(SESSION_RECHECK_EVENT, onDenied);
    };
  }, [refreshIdentity]);

  return <AuthContext.Provider value={{ ...state, refreshIdentity }}>{children}</AuthContext.Provider>;
}
