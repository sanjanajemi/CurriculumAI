import { LoaderCircle } from 'lucide-react';
export default function LoadingIndicator({ children = 'Checking your session…' }) {
  return <p className="loading" role="status"><LoaderCircle className="spin" size={20} aria-hidden="true" />{children}</p>;
}
