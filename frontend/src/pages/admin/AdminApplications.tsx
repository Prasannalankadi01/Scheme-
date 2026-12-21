import { CheckCircle2, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../../services/api";
import type { ApplicationStatus, SavedApplication } from "../../types";

const STATUSES: ApplicationStatus[] = ["Submitted", "Under Review", "Approved", "Rejected"];

export default function AdminApplications() {
  const [items, setItems] = useState<SavedApplication[]>([]);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<SavedApplication | null>(null);
  const [status, setStatus] = useState<ApplicationStatus>("Submitted");
  const [remark, setRemark] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      setItems(await api.adminApplications({
        q: q.trim() || undefined,
        status: statusFilter || undefined,
      }));
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load applications");
      setState("error");
    }
  }, [q, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(load, q ? 200 : 0);
    return () => clearTimeout(timer);
  }, [load, q]);

  function openReview(app: SavedApplication) {
    setSelected(app);
    setStatus(app.status);
    setRemark(app.admin_remark || "");
  }

  async function saveReview(e: FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setSaving(true);
    try {
      await api.adminUpdateApplication(selected.application_id, status, remark.trim() || undefined);
      setSelected(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update application");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-extrabold">Applications</h1>
        <p className="text-sm opacity-70">{items.length} matching applications</p>
      </div>

      <div className="glass grid gap-3 p-4 md:grid-cols-[1fr_220px]">
        <div className="relative">
          <Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" />
          <input className="field ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search ID, applicant, scheme, or contact..." />
        </div>
        <select className="field" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>

      {error && <div role="alert" className="glass border-rose-300 p-4 text-sm text-rose-700 dark:border-rose-500/40 dark:text-rose-300">{error}</div>}

      <div className="glass overflow-x-auto">
        {state === "loading" && !items.length ? (
          <div className="space-y-3 p-6">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-14" />)}</div>
        ) : !items.length ? (
          <p className="p-10 text-center text-sm opacity-65">No applications found.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase opacity-70 dark:border-white/10 dark:bg-white/5">
              <tr><th className="px-4 py-3">Application</th><th className="px-4 py-3">Applicant</th><th className="px-4 py-3">Scheme</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Submitted</th><th className="px-4 py-3 text-right">Action</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-white/10">
              {items.map((app) => (
                <tr key={app.application_id}>
                  <td className="px-4 py-3 font-mono text-xs font-bold">{app.application_id}</td>
                  <td className="px-4 py-3"><p className="font-semibold">{app.applicant_name}</p><p className="text-xs opacity-60">{app.user_contact || "No contact"}</p></td>
                  <td className="px-4 py-3"><p className="max-w-[220px] truncate font-medium">{app.scheme_name}</p><p className="text-xs opacity-60">{app.scheme_state}</p></td>
                  <td className="px-4 py-3"><span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold dark:bg-white/10">{app.status}</span></td>
                  <td className="px-4 py-3 text-xs">{new Date(app.created_at).toLocaleDateString()}</td>
                  <td className="px-4 py-3 text-right"><button type="button" className="btn-ghost !px-3 !py-1.5 text-xs" onClick={() => openReview(app)}>Review</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {selected && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && setSelected(null)}>
          <form onSubmit={saveReview} className="glass w-full max-w-lg space-y-4 p-6">
            <div><h2 className="text-xl font-bold">Review application</h2><p className="text-xs opacity-65">{selected.application_id}</p></div>
            <label className="block"><span className="mb-1 block text-sm font-medium">Status</span><select className="field" value={status} onChange={(e) => setStatus(e.target.value as ApplicationStatus)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></label>
            <label className="block"><span className="mb-1 block text-sm font-medium">Admin remark</span><textarea className="field min-h-28 resize-y" value={remark} onChange={(e) => setRemark(e.target.value)} placeholder="Add a note for the applicant..." /></label>
            <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setSelected(null)}>Cancel</button><button type="submit" disabled={saving} className="btn-primary"><CheckCircle2 size={16} />{saving ? "Saving..." : "Save review"}</button></div>
          </form>
        </div>
      )}
    </div>
  );
}
