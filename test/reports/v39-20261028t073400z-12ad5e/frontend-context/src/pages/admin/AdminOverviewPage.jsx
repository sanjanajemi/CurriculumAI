import { Link } from 'react-router-dom';
import { BookOpen, Users, ArrowUpRight, Plus } from 'lucide-react';
import SourceTable from '../../components/admin/SourceTable';
import { ListState } from '../../components/admin/AdminShared';

/**
 * Present AdminShell's source/user totals and a five-row source preview with shared lifecycle actions.
 * Counts use server pagination totals, not preview length; each resource retains its own retry state.
 * onUpload opens the shell-owned queue, so changing this route does not discard selected files.
 */
export default function AdminOverviewPage({ sources, users, actions, onUpload }) {
  return <><div className="admin-page-heading"><div><p className="admin-eyebrow">ADMINISTRATION</p><h1>Overview</h1><p>A clear view of your course knowledge base.</p></div></div>
    <div className="admin-metrics"><section><span className="admin-metric-icon"><BookOpen size={22} aria-hidden="true" /></span><div><h2>Knowledge sources</h2><strong>{sources.error ? '—' : sources.data?.count?.toLocaleString() ?? '—'}</strong><p>All registered course materials</p>{sources.error && <button className="admin-text-button" onClick={sources.refresh}>Retry source total</button>}</div></section><section><span className="admin-metric-icon"><Users size={22} aria-hidden="true" /></span><div><h2>Registered users</h2><strong>{users.error ? '—' : users.data?.count?.toLocaleString() ?? '—'}</strong><p>User accounts in CurriculumAI</p>{users.error && <button className="admin-text-button" onClick={users.refresh}>Retry user total</button>}</div></section></div>
    <section className="admin-surface"><div className="admin-section-heading"><div><h2>Source library preview</h2><p>A selection of materials in your source library.</p></div><div className="admin-source-actions"><Link to="/admin/sources" className="admin-text-button">View all sources<ArrowUpRight size={16} aria-hidden="true" /></Link><button className="admin-button primary admin-add-sources" onClick={onUpload}><span className="admin-add-icon"><Plus size={18} aria-hidden="true" /></span>Add sources</button></div></div><ListState resource={sources} emptyTitle="Your knowledge base starts here"><SourceTable sources={sources.data?.results.slice(0, 5) ?? []} {...actions} /></ListState></section>
    <section className="admin-principle"><BookOpen size={22} aria-hidden="true" /><div><h2>Course material comes first.</h2><p>Only indexed sources can ground user answers. Queued, failed and pending-deletion sources stay out of retrieval.</p></div></section>
  </>;
}
