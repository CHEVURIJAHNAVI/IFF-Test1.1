// Re-export placeholder intentionally kept empty; IAM screen written directly to ForecastAndAuditScreens -> wait, keep clean separation in AdminIamScreens.tsx!
import React, { useEffect, useState } from 'react';
import { KeyRound, Plus, Settings, ShieldAlert, Users } from 'lucide-react';
import { v1Api } from '../../services/v1Api';

export function AdminIamScreen() {
  const [users, setUsers] = useState<any[]>([]);
  const [roles, setRoles] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [newUser, setNewUser] = useState({
    user_id: '',
    display_name: '',
    email: '',
    title: 'Country Controller',
    department: 'Finance',
    role_id: 'ROLE-FC',
    countries: 'ID',
    approval_limit_usd: '0.00',
  });

  const load = () => {
    Promise.all([v1Api.adminUsers(), v1Api.adminRoles()])
      .then(([u, r]) => {
        setUsers(u.users || []);
        setRoles(r.roles || []);
      })
      .catch((e) => setMsg(e.message));
  };
  useEffect(load, []);

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      const cList = newUser.countries.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean);
      await v1Api.adminCreateUser({
        ...newUser,
        countries: cList.length ? cList : ['*'],
        entities: ['*'],
        plants: ['*'],
      });
      setMsg(`Created user ${newUser.user_id} with country scope [${cList.join(', ')}].`);
      setNewUser({ ...newUser, user_id: '', display_name: '', email: '' });
      load();
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  const toggleUser = async (uid: string) => {
    setMsg(null);
    try {
      await v1Api.adminToggleUser(uid);
      load();
    } catch (err: any) {
      setMsg(err.message);
    }
  };

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-lg border border-teal-border bg-teal-bg px-4 py-2.5 text-xs font-medium text-teal-dark">{msg}</div>}

      <form onSubmit={createUser} className="rounded-xl border border-line bg-white p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-navy">
          <Plus className="size-4 text-teal" /> Provision Platform User & Access Scope
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <input required placeholder="User ID (e.g. controller.th)" value={newUser.user_id} onChange={(e) => setNewUser({ ...newUser, user_id: e.target.value })} className="h-9 rounded-md border border-line px-3 text-xs" />
          <input required placeholder="Display Name" value={newUser.display_name} onChange={(e) => setNewUser({ ...newUser, display_name: e.target.value })} className="h-9 rounded-md border border-line px-3 text-xs" />
          <input required placeholder="Email" value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} className="h-9 rounded-md border border-line px-3 text-xs" />
          <select value={newUser.role_id} onChange={(e) => setNewUser({ ...newUser, role_id: e.target.value })} className="h-9 rounded-md border border-line px-3 text-xs">
            {roles.map((r) => (
              <option key={r.role_id} value={r.role_id}>{r.role_name}</option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input placeholder="Countries CSV (e.g. ID,TH or *)" value={newUser.countries} onChange={(e) => setNewUser({ ...newUser, countries: e.target.value })} className="h-9 w-56 rounded-md border border-line px-3 text-xs" />
          <button type="submit" className="h-9 rounded-md bg-teal px-4 text-xs font-semibold text-white hover:bg-teal-dark">Provision User</button>
        </div>
      </form>

      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Users className="size-4 text-teal" /> Authorized Users, Roles & Geographic Scopes ({users.length})
        </h3>
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-subtle text-muted">
              <tr>
                <th className="px-3 py-2">User</th>
                <th className="px-3 py-2">Role(s)</th>
                <th className="px-3 py-2">Countries</th>
                <th className="px-3 py-2">Plants</th>
                <th className="px-3 py-2 text-right">Approval Limit</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {users.map((u) => (
                <tr key={u.user_id} className="hover:bg-subtle">
                  <td className="px-3 py-2"><div className="font-semibold text-navy">{u.display_name}</div><div className="font-mono text-[11px] text-muted">{u.user_id}</div></td>
                  <td className="px-3 py-2">{(u.roles || []).map((r: any) => r.role_name).join(', ')}</td>
                  <td className="px-3 py-2 font-mono">{(u.scope?.countries || ['*']).join(', ')}</td>
                  <td className="px-3 py-2 font-mono">{(u.scope?.plants || ['*']).join(', ')}</td>
                  <td className="px-3 py-2 text-right font-mono">${Number(u.scope?.approval_limit_usd || 0).toLocaleString()}</td>
                  <td className="px-3 py-2"><span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${u.is_active ? 'bg-ok-bg text-ok' : 'bg-danger-bg text-danger-dark'}`}>{u.is_active ? 'Active' : 'Disabled'}</span></td>
                  <td className="px-3 py-2 text-right">
                    <button type="button" onClick={() => toggleUser(u.user_id)} className="rounded border border-line px-2 py-1 text-[11px] font-medium text-ink hover:bg-subtle">
                      {u.is_active ? 'Deactivate' : 'Activate'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <KeyRound className="size-4 text-teal" /> 9 Proposed Enterprise Personas & Least-Privilege Boundaries
        </h3>
        <div className="grid gap-3 md:grid-cols-3">
          {roles.map((r) => (
            <div key={r.role_id} className="rounded-lg border border-line bg-subtle p-3.5 text-xs">
              <div className="font-semibold text-navy">{r.role_name}</div>
              <p className="mt-1 text-[11px] text-muted">{r.description}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {(r.permissions || []).slice(0, 5).map((p: string) => (
                  <span key={p} className="rounded border border-line bg-white px-1.5 py-0.5 font-mono text-[10px] text-ink">{p}</span>
                ))}
                {(r.permissions || []).length > 5 && <span className="text-[10px] font-semibold text-teal">+{(r.permissions || []).length - 5} more</span>}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function AdminSecurityScreen() {
  const [events, setEvents] = useState<any[]>([]);
  const [policies, setPolicies] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.adminSecurityEvents().then((d) => setEvents(d.permission_changes || [])).catch((e) => setErr(e.message));
    v1Api.getPolicies().then(setPolicies).catch(() => {});
  }, []);

  return (
    <div className="space-y-5">
      {err && <div className="rounded-md border border-danger-border bg-danger-bg p-3 text-xs text-danger-dark">{err}</div>}
      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <ShieldAlert className="size-4 text-amber" /> Security Monitoring & IAM Permission Change Log
        </h3>
        {events.length === 0 ? (
          <div className="rounded-lg bg-subtle p-4 text-xs text-muted">No IAM modifications recorded yet. Provisioning or scope updates appear here immediately.</div>
        ) : (
          <div className="max-h-60 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-subtle text-muted">
                <tr>
                  <th className="px-3 py-2">Change ID</th>
                  <th className="px-3 py-2">Admin Actor</th>
                  <th className="px-3 py-2">Target User</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {events.map((ev) => (
                  <tr key={ev.change_id} className="hover:bg-subtle">
                    <td className="px-3 py-2 font-mono font-semibold text-navy">{ev.change_id}</td>
                    <td className="px-3 py-2">{ev.actor_id}</td>
                    <td className="px-3 py-2 font-mono">{ev.target_user_id}</td>
                    <td className="px-3 py-2 font-semibold text-teal">{ev.action}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{String(ev.created_at).slice(0, 19)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {policies.length > 0 && (
        <div className="rounded-xl border border-line bg-white p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
            <Settings className="size-4 text-teal" /> Platform Threshold Configuration (config_policies)
          </h3>
          <div className="space-y-2">
            {policies.map((p) => (
              <div key={p.policy_key} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-subtle p-3 text-xs">
                <div>
                  <div className="font-mono font-semibold text-navy">{p.policy_key}</div>
                  <div className="text-[11px] text-muted">{p.description}</div>
                </div>
                <span className="rounded border border-line bg-white px-2.5 py-1 font-mono font-semibold text-teal-dark">{p.policy_value}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
