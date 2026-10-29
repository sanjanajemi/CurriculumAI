import { useState } from 'react';
import Dialog from '../common/Dialog';
import Button from '../common/Button';
import FormField from '../common/FormField';
import { deleteAccount } from '../../api/chat';
import { chatError } from '../../utils/chat';

/**
 * Require current-password input plus explicit acknowledgement before scheduling account deletion.
 * Django returns the pending account/deadline to onScheduled; the parent displays the undo window.
 * Keep rejected submissions in this busy-guarded dialog with safe feedback, clear the password after
 * each API attempt, and retain no dialog state once the parent unmounts it.
 */
export default function DeleteAccountDialog({ onClose, onScheduled }) {
  const [password, setPassword] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (event) => {
    event.preventDefault();
    if (busy || !confirmed || !password) return;
    setBusy(true); setError('');
    try { const account = await deleteAccount(password); setPassword(''); onScheduled(account); }
    catch (failure) { setPassword(''); setError(failure.fields?.current_password || chatError(failure)); setBusy(false); }
  };
  return <Dialog title="Delete your account?" onClose={onClose} busy={busy}>
    <p className="account-risk-warning">Your account and saved conversations will be permanently deleted after two minutes. You can undo during that window. After it expires, deletion cannot be undone.</p>
    <form onSubmit={submit}>
      <FormField name="delete-account-password" label="Current password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} maxLength={1024} disabled={busy} required />
      <label className="confirmation-check"><input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} disabled={busy} /> I understand this permanently deletes my account and chats.</label>
      {error && <p className="dialog-error" role="alert">{error}</p>}
      <div className="dialog-actions"><Button type="button" variant="secondary" onClick={onClose} disabled={busy}>Keep account</Button><Button type="submit" className="button-danger" pending={busy} disabled={!confirmed || !password}>Delete account</Button></div>
    </form>
  </Dialog>;
}
