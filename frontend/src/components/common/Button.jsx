import { ArrowRight, LoaderCircle } from 'lucide-react';

export default function Button({ children, pending = false, arrow = false, variant = 'primary', className = '', disabled, ...props }) {
  return <button className={`button button-${variant} ${className}`} disabled={disabled || pending} aria-busy={pending || undefined} {...props}>
    <span>{children}</span>{pending ? <LoaderCircle className="spin" size={18} aria-hidden="true" /> : arrow ? <ArrowRight size={18} aria-hidden="true" /> : null}
  </button>;
}
