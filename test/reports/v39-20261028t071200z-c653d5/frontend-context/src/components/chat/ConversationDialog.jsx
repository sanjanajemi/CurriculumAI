import { useState } from 'react';
import Dialog from '../common/Dialog';
import Button from '../common/Button';
import { chatError, TITLE_LENGTH } from '../../utils/chat';

/**
 * Confirm deletion or edit the title of the selected saved conversation.
 * Await the workspace's mutation callback before closing; retain the dialog with safe
 * feedback on failure. Busy state prevents repeated submission and modal dismissal.
 */
export default function ConversationDialog({ action, conversation, onClose, onRename, onDelete }) {
  const [title, setTitle] = useState(conversation.title);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const rename = action === 'rename';
  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    if (rename && !title.trim()) { setError('Enter a title for this chat.'); return; }
    setBusy(true); setError('');
    try { await (rename ? onRename(conversation, title.trim()) : onDelete(conversation)); onClose(); }
    catch (failure) { setError(failure.fields?.title || chatError(failure)); setBusy(false); }
  };
  return <Dialog title={rename ? 'Rename chat' : 'Delete this chat?'} onClose={onClose} busy={busy}>
    <form onSubmit={submit}>
      {rename ? <div className="form-field"><label htmlFor="conversation-title">Chat title</label><input className="input" id="conversation-title" value={title} maxLength={TITLE_LENGTH} onChange={(event) => setTitle(event.target.value)} disabled={busy} /></div>
        : <p>This permanently deletes <strong>{conversation.title}</strong> and its messages from your history. This cannot be undone.</p>}
      {error && <p className="dialog-error" role="alert">{error}</p>}
      <div className="dialog-actions"><Button type="button" variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button><Button type="submit" pending={busy} className={rename ? '' : 'button-danger'}>{rename ? 'Save title' : 'Delete chat'}</Button></div>
    </form>
  </Dialog>;
}
