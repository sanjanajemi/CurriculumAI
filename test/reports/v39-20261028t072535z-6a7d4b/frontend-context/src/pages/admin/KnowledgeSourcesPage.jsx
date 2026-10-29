import { Plus } from 'lucide-react';
import SourceTable from '../../components/admin/SourceTable';
import { ListState, Pagination, RefreshButton } from '../../components/admin/AdminShared';
/**
 * Present AdminShell's current source page, lifecycle actions and aggregate usage counts.
 * Shared ListState/Pagination handle refresh/errors and navigation; onUpload opens the retained
 * upload queue. SourceTable delegates mutations to the shell rather than managing ingestion here.
 */
export default function KnowledgeSourcesPage({ sources, actions, onUpload }) {
  return <><div className="admin-page-heading"><div><p className="admin-eyebrow">COURSE KNOWLEDGE</p><h1>Knowledge Sources</h1><p>Manage the materials behind course-grounded answers.</p></div></div><section className="admin-surface"><div className="admin-section-heading"><div><h2>Source library</h2><p>PDF, PowerPoint, Word and public websites.</p></div><div className="admin-source-actions"><RefreshButton onClick={sources.refresh} busy={sources.loading} /><button className="admin-button primary admin-add-sources" onClick={onUpload}><span className="admin-add-icon"><Plus size={18} aria-hidden="true" /></span>Add sources</button></div></div><ListState resource={sources} emptyTitle="No knowledge sources yet"><SourceTable sources={sources.data?.results ?? []} {...actions} /></ListState><Pagination resource={sources} label="Sources" /></section><p className="admin-caption">Usage counts are aggregates of Tier 1 citations. No user conversations are accessible here.</p></>;
}
