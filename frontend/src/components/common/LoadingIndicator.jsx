import { LoaderCircle } from 'lucide-react';
/** Announce a caller's pending operation through a status region; CSS respects reduced motion. */
export default function LoadingIndicator({ children = 'Checking your session…' }) {
  return <p className="loading" role="status"><LoaderCircle className="spin" size={20} aria-hidden="true" />{children}</p>;
}
