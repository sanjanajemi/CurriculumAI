/** Backend lifecycle labels, readable independently of colour. */
import { SOURCE_STATUS } from '../../utils/admin';
export default function SourceStatusBadge({ status }) {
  return <span className={`admin-status status-${status?.toLowerCase()}`}>{SOURCE_STATUS[status] ?? 'Status unavailable'}</span>;
}
