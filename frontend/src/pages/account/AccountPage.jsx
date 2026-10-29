import { useState } from 'react';
import { Link, useOutletContext } from 'react-router-dom';
import { ChevronRight, KeyRound, Mail, TriangleAlert } from 'lucide-react';
import { undoAccountDeletion } from '../../api/account';
import { accountError, passwordDate } from '../../utils/account';
import Button from '../../components/common/Button';
import Notice from '../../components/common/Notice';
import DeleteAccountDialog from '../../components/account/DeleteAccountDialog';

/**
 * Present AccountLayout's own-account details and links to dedicated credential forms.
 * Manage the deletion-confirmation dialog and server-confirmed undo result; a pending deletion
 * replaces security links with the countdown/undo controls. receive updates shared account state,
 * while local busy/error state keeps rejected actions visible without inventing a new deadline.
 */
export default function AccountPage() {
  const { account, remaining, receive, setNotice } = useOutletContext();
  const [dialog, setDialog] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = !!account.deletion_requested_at;
  /** Request cancellation only while the displayed/server flags permit; Django rechecks the deadline. */
  const undo = async () => {
    if (busy || !account.can_undo || !remaining) return;
    setBusy(true); setError('');
    try { receive(await undoAccountDeletion()); setNotice('Deletion cancelled. Your account and chats are safe.'); }
    catch (failure) { setError(accountError(failure)); }
    finally { setBusy(false); }
  };
  return <><div className="account-page-title"><span className="account-eyebrow">ACCOUNT & SECURITY</span><h1>My Account</h1><p>Manage your sign-in details and account privacy.</p></div>
    <div className="account-overview-stack">
      <section className="account-card account-details" aria-labelledby="account-details-heading"><h2 id="account-details-heading">Account details</h2><dl>
        <div><dt>Email address</dt><dd>{account.email}</dd></div>
        <div><dt>Password last changed</dt><dd>{account.password_changed_at ? <time dateTime={account.password_changed_at}>{passwordDate(account.password_changed_at)}</time> : 'Not recorded yet'}</dd></div>
      </dl></section>
      <section className="account-card account-security" aria-labelledby="security-heading"><h2 id="security-heading">Security</h2>
        {pending ? <p>Undo pending deletion before changing your sign-in details.</p> : <>
          <Link to="/account/change-email"><Mail size={20} aria-hidden="true" /><span>Change email address<small>Confirm your password and verify your new email.</small></span><ChevronRight size={18} aria-hidden="true" /></Link>
          <Link to="/account/change-password"><KeyRound size={20} aria-hidden="true" /><span>Change password<small>Use your current password to choose a new one.</small></span><ChevronRight size={18} aria-hidden="true" /></Link>
        </>}
      </section>
      <section className="account-danger-zone" aria-labelledby="danger-heading"><div className="account-section-heading"><TriangleAlert size={20} aria-hidden="true" /><h2 id="danger-heading">Danger zone</h2></div>
        {pending ? <><p className="account-risk-warning">Account deletion is pending. Your account and saved conversations will be permanently removed after the two-minute undo period.</p>
          <div className="account-deletion-countdown" role="timer" aria-label="Time remaining to undo deletion">{remaining ? `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')} remaining to undo` : 'Undo window closed. Awaiting permanent cleanup.'}</div>
          <Button onClick={undo} pending={busy} disabled={!account.can_undo || !remaining}>Undo deletion — keep my account</Button><p className="field-hint">Refreshing or closing the page does not extend the deadline.</p>
        </> : <><h3>Delete account</h3><p>Deleting your account permanently removes your account data and saved conversations. You'll have <strong>two minutes to undo</strong> before it becomes irreversible.</p><Button className="button-danger" variant="secondary" onClick={() => setDialog(true)} disabled={busy}>Delete my account</Button></>}
        <Notice error>{error}</Notice>
      </section>
    </div>
    {dialog && <DeleteAccountDialog onClose={() => setDialog(false)} onScheduled={(result) => { receive(result); setDialog(false); setNotice('Deletion scheduled. You can still undo below.'); }} />}
  </>;
}
