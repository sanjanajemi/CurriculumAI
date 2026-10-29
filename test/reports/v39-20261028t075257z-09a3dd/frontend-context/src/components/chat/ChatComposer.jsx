import { useLayoutEffect, useRef } from 'react';
import { ArrowUp } from 'lucide-react';
import { byteLength, QUESTION_BYTES } from '../../utils/chat';

/**
 * Controlled question input: the parent owns value, validation, pending state and sending.
 * Resize to the draft up to 180px; enforce the UTF-8 request budget without rewriting code.
 * Enter sends, Shift+Enter adds a line, and IME composition is left to the browser.
 * Pending answers make the draft read-only; the guest flag changes the persistence notice.
 */
export default function ChatComposer({ value, onChange, onSend, pending, disabled, error, guest }) {
  const input = useRef(null);
  useLayoutEffect(() => {
    input.current.style.height = 'auto';
    input.current.style.height = `${Math.min(180, input.current.scrollHeight)}px`;
  }, [value]);
  const overLimit = byteLength(value) > QUESTION_BYTES;
  return <div className="composer-area"><form className={`chat-composer ${error || overLimit ? 'composer-invalid' : ''}`} onSubmit={(event) => { event.preventDefault(); if (!disabled && !pending) onSend(); }}>
    <label className="sr-only" htmlFor="chat-question">Your programming question</label>
    <textarea ref={input} id="chat-question" rows={1} value={value} placeholder="Ask a question…" disabled={disabled} readOnly={pending} aria-invalid={Boolean(error || overLimit)} aria-describedby="composer-help composer-error"
      onChange={(event) => onChange(event.target.value)} onKeyDown={(event) => {
        if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (!disabled && !pending) onSend(); }
      }} />
    <button className="send-question" type="submit" aria-label="Send question" disabled={disabled || pending || !value.trim() || overLimit}><ArrowUp size={20} /></button>
  </form>
  <p id="composer-error" className="composer-error" role={error || overLimit ? 'alert' : undefined}>{error || (overLimit ? 'Your question is too long. Please shorten it before sending.' : '')}</p>
  <div id="composer-help" className="composer-help"><span>{guest ? 'Guest chats are not saved.' : 'Saved privately to your account.'}</span><span>Shift + Enter for a new line</span></div>
  </div>;
}
