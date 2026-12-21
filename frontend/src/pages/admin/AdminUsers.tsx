import { AnimatePresence, motion } from "framer-motion";
import { Ban, CheckCircle2, Eye, RefreshCw, Search, Shield, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../../contexts/AuthContext";
import { api } from "../../services/api";
import type { AuthUser, SavedApplication, StoredDocument } from "../../types";

interface UserDetailState {
  user: AuthUser;
  applications: SavedApplication[];
  documents: StoredDocument[];
}

export default function AdminUsers() {
  const { user: currentAdmin } = useAuth();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [q, setQ] = useState("");
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [detail, setDetail] = useState<UserDetailState | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      setUsers(await api.adminUsers(q.trim() || undefined));
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
      setState("error");
    }
  }, [q]);

  useEffect(() => {
    const timer = setTimeout(load, q ? 200 : 0);
    return () => clearTimeout(timer);
  }, [load, q]);

  async function viewProfile(id: number) {
    setDetailLoading(true);
    try {
      setDetail(await api.adminUserDetail(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load user profile");
    } finally {
      setDetailLoading(false);
    }
  }

  async function toggleBlock(target: AuthUser) {
    setBusyId(target.id);
    setError("");
    try {
      const updated = await api.adminSetUserActive(target.id, !target.is_active);
      setUsers((prev) =>
        prev.map((u) => (u.id === target.id ? { ...u, is_active: updated.is_active } : u)),
      );
      if (detail?.user.id === target.id) {
        setDetail({ ...detail, user: updated });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update user status");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-extrabold">Users</h1>
        <p className="text-sm opacity-70">
          {users.length} account{users.length === 1 ? "" : "s"} · Blocking immediately invalidates the user&apos;s active sessions.
        </p>
      </div>

      <div className="glass p-4">
        <div className="relative max-w-md">
          <Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" />
          <input
            className="field ps-9"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search by name, email, mobile, or state..."
          />
        </div>
      </div>

      {error && (
        <div role="alert" className="glass flex items-center justify-between gap-3 border-rose-300 bg-rose-50/80 p-4 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200">
          <span>{error}</span>
          <button type="button" className="btn-ghost !py-1 text-xs" onClick={load}>
            <RefreshCw size={13} /> Retry
          </button>
        </div>
      )}

      <div className="glass overflow-hidden">
        {state === "loading" && !users.length ? (
          <div className="space-y-3 p-6">
            {[0, 1, 2].map((i) => (
              <div key={i} className="skeleton h-12" />
            ))}
          </div>
        ) : !users.length ? (
          <p className="p-10 text-center text-sm opacity-65">No users found.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase opacity-70 dark:border-white/10 dark:bg-white/5">
                <tr>
                  <th className="px-4 py-3">User</th>
                  <th className="px-4 py-3">Contact</th>
                  <th className="px-4 py-3">State</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-white/10">
                {users.map((u) => {
                  const isSelf = currentAdmin?.id === u.id;
                  return (
                    <tr key={u.id}>
                      <td className="px-4 py-3">
                        <p className="font-semibold">{u.full_name}</p>
                        <p className="text-xs opacity-55">
                          Joined {new Date(u.created_at).toLocaleDateString()}
                        </p>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {u.email && <p>{u.email}</p>}
                        {u.mobile_number && <p className="opacity-70">{u.mobile_number}</p>}
                      </td>
                      <td className="px-4 py-3 text-xs">{u.state || "—"}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold ${
                            u.role === "admin"
                              ? "bg-saffron/20 text-ink dark:text-saffron"
                              : "bg-slate-200/70 text-slate-700 dark:bg-white/10 dark:text-slate-300"
                          }`}
                        >
                          {u.role === "admin" && <Shield size={11} />}
                          {u.role || "user"}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                            u.is_active
                              ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                              : "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                          }`}
                        >
                          {u.is_active ? "Active" : "Blocked"}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            className="btn-ghost !px-2.5 !py-1.5 text-xs"
                            disabled={detailLoading}
                            onClick={() => viewProfile(u.id)}
                          >
                            <Eye size={14} /> Profile
                          </button>
                          <button
                            type="button"
                            disabled={busyId === u.id || isSelf}
                            title={isSelf ? "You cannot block yourself" : u.is_active ? "Block user" : "Unblock user"}
                            onClick={() => toggleBlock(u)}
                            className={`btn-ghost !px-2.5 !py-1.5 text-xs ${
                              u.is_active
                                ? "!border-rose-300 text-rose-600 hover:!bg-rose-50 dark:!border-rose-500/30 dark:text-rose-400"
                                : "!border-emerald-300 text-emerald-700 hover:!bg-emerald-50 dark:!border-emerald-500/30 dark:text-emerald-300"
                            }`}
                          >
                            {u.is_active ? <Ban size={14} /> : <CheckCircle2 size={14} />}
                            {u.is_active ? "Block" : "Unblock"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* User Profile Modal */}
      <AnimatePresence>
        {detail && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4 backdrop-blur-xs"
          >
            <motion.div
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              className="glass max-h-[90vh] w-full max-w-2xl overflow-y-auto p-6 space-y-5"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-xl font-bold">{detail.user.full_name}</h2>
                  <p className="text-xs opacity-65">
                    {detail.user.email || "No email"} · {detail.user.mobile_number || "No mobile"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setDetail(null)}
                  className="rounded-lg p-1.5 hover:bg-slate-100 dark:hover:bg-white/10"
                >
                  <X size={18} />
                </button>
              </div>

              <dl className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 p-4 text-sm sm:grid-cols-3 dark:border-white/10">
                <div>
                  <dt className="text-xs opacity-60">State</dt>
                  <dd className="font-semibold">{detail.user.state || "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs opacity-60">District</dt>
                  <dd className="font-semibold">{detail.user.district || "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs opacity-60">Age / Gender</dt>
                  <dd className="font-semibold">
                    {detail.user.age ?? "—"} / {detail.user.gender || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs opacity-60">Occupation</dt>
                  <dd className="font-semibold">{detail.user.occupation_category || "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs opacity-60">Income Range</dt>
                  <dd className="font-semibold">{detail.user.annual_income_range || "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs opacity-60">Language</dt>
                  <dd className="font-semibold uppercase">{detail.user.preferred_language}</dd>
                </div>
              </dl>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
