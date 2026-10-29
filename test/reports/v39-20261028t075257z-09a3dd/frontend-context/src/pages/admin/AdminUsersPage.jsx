import { ListState, Pagination, RefreshButton } from '../../components/admin/AdminShared';
/**
 * Present the shell's paginated user resource with refresh/loading/error/empty states.
 * Show only backend-provided email and coarse Active/Inactive status; this view has no
 * per-user conversation, exact activity-time or account-editing controls.
 */
export default function AdminUsersPage({ users }) {
  return <><div className="admin-page-heading"><div><p className="admin-eyebrow">USER ACCOUNTS</p><h1>Users</h1><p>A privacy-minded view of registered users.</p></div></div><section className="admin-surface"><div className="admin-section-heading"><div><h2>Registered users</h2><p>Activity status is provided by the backend.</p></div><RefreshButton onClick={users.refresh} busy={users.loading} /></div><ListState resource={users} emptyTitle="No registered users yet"><div className="admin-table-wrap"><table className="admin-table user-table"><caption className="sr-only">User email and activity status</caption><thead><tr><th scope="col">Email address</th><th scope="col">Status</th></tr></thead><tbody>{users.data?.results.map((user) => <tr key={user.email}><td>{user.email}</td><td><span className={`admin-status ${user.status === 'Active' ? 'status-indexed' : 'status-queued'}`}>{user.status}</span></td></tr>)}</tbody></table></div></ListState><Pagination resource={users} label="Users" /></section><p className="admin-caption">User questions, conversations and precise activity times are private.</p></>;
}
