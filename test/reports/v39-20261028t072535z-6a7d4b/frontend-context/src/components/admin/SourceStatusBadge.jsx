import { SOURCE_STATUS } from '../../utils/admin';
/** Translate a backend lifecycle value to a text badge, with an explicit fallback for unknown status. */
export default function SourceStatusBadge({ status }) {
  return <span className={`admin-status status-${status?.toLowerCase()}`}>{SOURCE_STATUS[status] ?? 'Status unavailable'}</span>;
}
