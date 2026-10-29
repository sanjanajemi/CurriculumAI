/** Shared list states and pagination use only the backend's paginated totals. */
import { ArrowLeft, ArrowRight, RefreshCw } from 'lucide-react';
import LoadingIndicator from '../common/LoadingIndicator';
import { pageFromLink } from '../../utils/admin';

export function RefreshButton({ onClick, busy }) {
  return <button type="button" className="admin-button quiet" onClick={onClick} disabled={busy}><RefreshCw size={16} aria-hidden="true" />Refresh</button>;
}
/** Render a useAdminPage resource's loading/error/empty state, or its supplied list children. */
export function ListState({ resource, emptyTitle, children }) {
  if (!resource.data && resource.loading) return <div className="admin-empty"><LoadingIndicator /></div>;
  if (resource.error) return <div className="admin-feedback error" role="alert">{resource.error}<button className="admin-text-button" onClick={resource.refresh}>Try again</button></div>;
  if (!resource.data?.results.length) return <div className="admin-empty"><h3>{emptyTitle}</h3><p>New records will appear here when available.</p></div>;
  return children;
}
/**
 * Navigate a useAdminPage resource using server counts and page numbers extracted from links.
 * Never fetch a returned absolute URL directly; disable navigation while the resource is loading.
 */
export function Pagination({ resource, label }) {
  const { data, page, setPage, loading } = resource;
  if (!data || data.count === 0) return null;
  return <nav className="admin-pagination" aria-label={`${label} pagination`}><span>{data.count.toLocaleString()} {label.toLowerCase()} · Page {page}</span><div>
    <button className="admin-button quiet" disabled={loading || !data.previous} onClick={() => setPage(pageFromLink(data.previous) ?? Math.max(1, page - 1))}><ArrowLeft size={16} aria-hidden="true" />Previous</button>
    <button className="admin-button quiet" disabled={loading || !data.next} onClick={() => setPage(pageFromLink(data.next) ?? page + 1)}>Next<ArrowRight size={16} aria-hidden="true" /></button>
  </div></nav>;
}
