/** Native modal semantics provide focus trapping, Escape handling and inert background content. */
import { useEffect, useId, useRef } from 'react';
import { X } from 'lucide-react';

/** Restore focus on unmount and block Escape while busy.
 * suspended closes without unmounting, preserving File inputs during session checks.
 */
export default function Dialog({ title, children, onClose, busy = false, className = '', suspended = false }) {
  const dialog = useRef(null);
  const titleId = useId();
  useEffect(() => {
    const element = dialog.current;
    const trigger = document.activeElement;
    return () => {
      element.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
      else (document.getElementById('chat-question') ?? document.getElementById('admin-main'))?.focus();
    };
  }, []);
  useEffect(() => {
    // File choosers return window focus before input change. Close the modal
    // during identity verification without detaching its native file input.
    const element = dialog.current;
    if (suspended) element.close();
    else if (!element.open) element.showModal();
  }, [suspended]);
  const trapFocus = (event) => {
    if (event.key !== 'Tab') return;
    const focusable = [...dialog.current.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), textarea:not(:disabled), select:not(:disabled), summary, [tabindex="0"]')]
      .filter((element) => element.getClientRects().length > 0);
    const first = focusable[0]; const last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
  };
  return <dialog ref={dialog} className={`workspace-dialog ${className}`} aria-labelledby={titleId}
    onKeyDown={trapFocus} onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
    <div className="dialog-heading"><h2 id={titleId}>{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={onClose} disabled={busy}><X size={20} /></button></div>
    {children}
  </dialog>;
}
