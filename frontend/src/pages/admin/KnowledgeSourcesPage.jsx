/** Paginated source management; actions operate through backend lifecycle endpoints. */
import { Plus } from 'lucide-react';
import SourceTable from '../../components/admin/SourceTable';
import { ListState, Pagination, RefreshButton } from '../../components/admin/AdminShared';
export default function KnowledgeSourcesPage({ sources, actions, onUpload }) {
  return <><div className="admin-page-heading"><div><p className="admin-eyebrow">COURSE KNOWLEDGE</p><h1>Knowledge Sources</h1><p>Manage the materials behind course-grounded answers.</p></div><button className="admin-button primary" onClick={onUpload}><Plus size={18} aria-hidden="true" />Add sources</button></div><section className="admin-surface"><div className="admin-section-heading"><div><h2>Source library</h2><p>PDF, PowerPoint, Word and public websites.</p></div><RefreshButton onClick={sources.refresh} busy={sources.loading} /></div><ListState resource={sources} emptyTitle="No knowledge sources yet"><SourceTable sources={sources.data?.results ?? []} {...actions} /></ListState><Pagination resource={sources} label="Sources" /></section><p className="admin-caption">Usage counts are aggregates of Tier 1 citations. No student conversations are accessible here.</p></>;
}
