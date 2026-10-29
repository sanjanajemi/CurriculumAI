import { useEffect, useRef, useState } from 'react';
import { Check, Copy } from 'lucide-react';

/**
 * Copy only the supplied message text, preserving Markdown and newlines without
 * reading rendered UI metadata. Feedback stays local; clipboard denial never
 * retries generation or writes to the backend. Clean up feedback on unmount.
 */
export default function CopyMessageButton({ text, kind }) {
  const [status, setStatus] = useState('idle');
  const mounted = useRef(false);
  const timer = useRef(null);
  const busy = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; clearTimeout(timer.current); };
  }, []);

  /** Browser permissions/secure-context restrictions become safe inline feedback. */
  async function copy() {
    if (busy.current) return;
    busy.current = true;
    clearTimeout(timer.current);
    setStatus('copying');
    try {
      await navigator.clipboard.writeText(text);
      if (!mounted.current) return;
      setStatus('copied');
      timer.current = setTimeout(() => setStatus('idle'), 2000);
    } catch {
      if (mounted.current) setStatus('failed');
    } finally { busy.current = false; }
  }

  return <div className="message-copy-actions">
    <button type="button" className="message-copy-button" aria-label={`Copy ${kind}`} title={`Copy ${kind}`} onClick={copy} disabled={status === 'copying'}>
      {status === 'copied' ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
    </button>
    <span className="message-copy-feedback" role="status">{status === 'copied' ? 'Copied!' : status === 'failed' ? 'Couldn’t copy. Try again or select the text to copy.' : ''}</span>
  </div>;
}
