import { useEffect, useRef } from 'react';
import { CircleAlert, CircleCheck } from 'lucide-react';

/** Error focus and live announcements make async form results available without relying on colour. */
export default function Notice({ children, error = false }) {
  const ref = useRef(null);
  useEffect(() => { if (error && children) ref.current?.focus(); }, [children, error]);
  if (!children) return null;
  return <div ref={ref} className={`notice ${error ? 'notice-error' : 'notice-success'}`} role={error ? 'alert' : 'status'} tabIndex={error ? -1 : undefined}>
    {error ? <CircleAlert size={19} aria-hidden="true" /> : <CircleCheck size={19} aria-hidden="true" />}<div>{children}</div>
  </div>;
}
