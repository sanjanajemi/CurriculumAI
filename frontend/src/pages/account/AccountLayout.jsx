import { useCallback, useEffect, useState } from 'react';
import { Link, Outlet, useOutletContext } from 'react-router-dom';
import { ArrowLeft, Menu } from 'lucide-react';
import { getAccount } from '../../api/account';
import useCountdown from '../../hooks/useCountdown';
import { accountError, localDeadline } from '../../utils/account';
import Button from '../../components/common/Button';
import LoadingIndicator from '../../components/common/LoadingIndicator';
import Notice from '../../components/common/Notice';

/**
 * Load the session owner's account inside StudentWorkspace and share it with nested security pages.
 * Outlet context supplies account, display-only remaining seconds, receive (apply an API result)
 * and setNotice. Read only when the session is verified; poll pending deletion until server cleanup
 * resolves it. Initial-load failures offer retry; cleanup cancels reads/timers. No timer deletes data.
 */
export default function AccountLayout() {
  const { sessionReady, openNavigation, accountError: logoutError } = useOutletContext();
  const [account, setAccount] = useState(null);
  const [deadline, setDeadline] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [revision, setRevision] = useState(0);
  const remaining = useCountdown(deadline);
  /** Apply confirmed account state and convert its server deadline once to the browser display clock. */
  const receive = useCallback((result) => {
    setAccount(result);
    setDeadline(result.delete_after ? localDeadline(result.delete_after, result.server_time) : 0);
  }, []);
  useEffect(() => {
    if (!sessionReady) return;
    let disposed = false; let timer; let controller;
    const load = async () => {
      controller = new AbortController();
      try { const result = await getAccount(controller.signal); if (!disposed) { receive(result); setError(''); } }
      catch (failure) { if (!disposed) setError(accountError(failure)); }
      finally {
        // Schedule after completion to avoid overlapping requests while cleanup runs.
        if (!disposed && account?.deletion_requested_at) timer = setTimeout(load, 3000);
      }
    };
    load();
    return () => { disposed = true; clearTimeout(timer); controller?.abort(); };
  }, [sessionReady, account?.deletion_requested_at, receive, revision]);
  return <main className="account-workspace" id="main">
      <header className="account-mobile-header"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={openNavigation}><Menu size={22} aria-hidden="true" /></button><span>My Account</span><Link to="/chat" className="icon-button" aria-label="Back to chats"><ArrowLeft size={20} aria-hidden="true" /></Link></header>
      <div className="account-page-container">
        <div className="account-page-content"><Notice error>{error}</Notice><Notice error>{logoutError}</Notice><Notice>{notice}</Notice>
          {!account ? error ? <Button onClick={() => setRevision((value) => value + 1)}>Retry account settings</Button> : <LoadingIndicator />
            : <Outlet context={{ account, remaining, receive, setNotice }} />}
        </div>
      </div>
  </main>;
}
