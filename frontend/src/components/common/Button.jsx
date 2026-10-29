import { ArrowRight, LoaderCircle } from 'lucide-react';

/**
 * Shared visual button; pending disables interaction, announces busy state and replaces the arrow.
 * Callers supply action/type and any additional props; this component does not lock API submissions.
 */
export default function Button({ children, pending = false, arrow = false, variant = 'primary', className = '', disabled, ...props }) {
  return <button className={`button button-${variant} ${className}`} disabled={disabled || pending} aria-busy={pending || undefined} {...props}>
    <span>{children}</span>{pending ? <LoaderCircle className="spin" size={18} aria-hidden="true" /> : arrow ? <ArrowRight size={18} aria-hidden="true" /> : null}
  </button>;
}
