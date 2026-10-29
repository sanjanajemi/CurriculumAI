import { FileText, Globe, ArrowUpRight, RotateCcw, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import SourceStatusBadge from './SourceStatusBadge';
import { sourceName, stageLabel, undoSeconds } from '../../utils/admin';

/**
 * Tick the API's undo deadline for a pending source, clearing the interval on cleanup.
 * Expiry hides the undo action and displays awaiting-cleanup text; it never deletes locally
 * or creates a new grace period. onUndo submits to the server, which decides eligibility.
 */
export function UndoDeletion({ source, onUndo, busy }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!undoSeconds(source)) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [source]);
  const remaining = undoSeconds(source, now);
  return <div className="admin-undo">{remaining > 0 ? <><button className="admin-text-button" disabled={busy} onClick={() => onUndo(source)}>Undo deletion</button><span aria-live="off">{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, '0')} remaining</span></> : <span>Undo window ended; awaiting deletion.</span>}</div>;
}

/**
 * Render source rows with backend status/stage and distinct-user/conversation aggregates.
 * Callback props open details or request lifecycle actions; failed sources expose retry and
 * pending deletions expose a server-deadline countdown. busyId disables the affected mutation.
 * Statistics remain counts only, without identifying users or conversations.
 */
export default function SourceTable({ sources, onDetails, onDelete, onRetry, onUndo, busyId }) {
  return <div className="admin-table-wrap"><table className="admin-table source-table"><caption className="sr-only">Knowledge sources and aggregate course usage</caption><thead><tr><th scope="col">Source</th><th scope="col">Status</th><th scope="col">Course usage</th><th scope="col">Actions</th></tr></thead><tbody>{sources.map((source) => <tr key={source.id}>
    <td data-label="Source"><div className="admin-source-name"><span className="admin-file-icon">{source.source_type === 'WEBSITE' ? <Globe size={21} aria-hidden="true" /> : <FileText size={21} aria-hidden="true" />}</span><div><button className="admin-source-link" onClick={() => onDetails(source)}>{sourceName(source)}</button><span className="admin-source-type">{source.source_type === 'WEBSITE' ? 'Website' : source.source_type}</span></div></div></td>
    <td data-label="Status"><SourceStatusBadge status={source.status} />{source.status === 'PROCESSING' && <small className="admin-stage-label">{stageLabel(source.current_stage) || 'Preparing source'}</small>}{source.status === 'FAILED' && <small className="admin-stage-label">{stageLabel(source.failed_stage) || 'Processing stopped'}</small>}{source.status === 'PENDING_DELETION' && <UndoDeletion source={source} onUndo={onUndo} busy={busyId === source.id} />}</td>
    <td data-label="Course usage"><div className="admin-usage"><span><strong>{source.distinct_user_count ?? '—'}</strong> users</span><span><strong>{source.conversation_count ?? '—'}</strong> conversations</span></div></td>
    <td data-label="Actions"><div className="admin-row-actions"><button className="icon-button" aria-label={`View ${sourceName(source)}`} onClick={() => onDetails(source)}><ArrowUpRight size={18} /></button>{source.status === 'FAILED' && <button className="icon-button" aria-label={`Retry ${sourceName(source)}`} disabled={busyId === source.id} onClick={() => onRetry(source)}><RotateCcw size={18} /></button>}{source.status !== 'PENDING_DELETION' && <button className="icon-button admin-delete" aria-label={`Delete ${sourceName(source)}`} disabled={busyId === source.id} onClick={() => onDelete(source)}><Trash2 size={17} /></button>}</div></td>
  </tr>)}</tbody></table></div>;
}
