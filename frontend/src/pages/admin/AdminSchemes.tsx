import { AnimatePresence, motion } from "framer-motion";
import { Eye, EyeOff, Pencil, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../../services/api";
import type { AdminScheme, CatalogFacets } from "../../types";

const PAGE_SIZE = 20;

interface SchemeFormState {
  name: string;
  level: "State" | "Central" | "Union Territory";
  state: string;
  category: string;
  summary: string;
  benefit: string;
  official_url: string;
  apply_url: string;
  verification_status: "needs_verification" | "verified" | "demo";
  eligibility_text: string;
}

const EMPTY_FORM: SchemeFormState = {
  name: "",
  level: "State",
  state: "Andhra Pradesh",
  category: "education",
  summary: "",
  benefit: "",
  official_url: "",
  apply_url: "",
  verification_status: "needs_verification",
  eligibility_text: "",
};

function formatCategory(cat: string) {
  return cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function AdminSchemes() {
  const [items, setItems] = useState<AdminScheme[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [facets, setFacets] = useState<CatalogFacets>({
    levels: [],
    states: [],
    union_territories: [],
    all_states: [],
    categories: [],
    verification_statuses: [],
  });

  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [visibility, setVisibility] = useState<"all" | "active" | "hidden">("all");
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");

  // Add/Edit modal
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AdminScheme | null>(null);
  const [form, setForm] = useState<SchemeFormState>(EMPTY_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  // Delete confirmation modal
  const [deleteTarget, setDeleteTarget] = useState<AdminScheme | null>(null);
  const [deleting, setDeleting] = useState(false);

  const load = useCallback(async () => {
    setStatus("loading");
    setError("");
    try {
      const res = await api.adminSchemes({
        q: q.trim() || undefined,
        category: category || undefined,
        state: stateFilter || undefined,
        visibility,
        page,
        page_size: PAGE_SIZE,
      });
      setItems(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
      setFacets(res.facets);
      setStatus("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load schemes");
      setStatus("error");
    }
  }, [q, category, stateFilter, visibility, page]);

  useEffect(() => {
    const timer = setTimeout(load, q ? 220 : 0);
    return () => clearTimeout(timer);
  }, [load, q]);

  function openAdd() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormError("");
    setModalOpen(true);
  }

  function openEdit(s: AdminScheme) {
    setEditing(s);
    setForm({
      name: s.name,
      level: s.level,
      state: s.state,
      category: s.category,
      summary: s.summary,
      benefit: s.benefit || "",
      official_url: s.official_url || "",
      apply_url: s.apply_url || "",
      verification_status: s.verification_status,
      eligibility_text: s.eligibility_text || "",
    });
    setFormError("");
    setModalOpen(true);
  }

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    setFormError("");
    if (!form.name.trim() || !form.summary.trim() || !form.state.trim() || !form.category.trim()) {
      setFormError("Name, state, category, and summary are required.");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        ...form,
        official_url: form.official_url.trim() || null,
        apply_url: form.apply_url.trim() || null,
        documents: editing?.documents ?? [],
        steps: editing?.steps ?? [],
      };
      if (editing) {
        await api.adminUpdateScheme(editing.id, payload);
      } else {
        await api.adminCreateScheme(payload);
      }
      setModalOpen(false);
      await load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not save scheme");
    } finally {
      setSaving(false);
    }
  }

  async function toggleVisibility(s: AdminScheme) {
    setBusyId(s.id);
    try {
      await api.adminSetSchemeVisibility(s.id, !s.is_hidden);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update visibility");
    } finally {
      setBusyId("");
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.adminDeleteScheme(deleteTarget.id);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete scheme");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold">Schemes</h1>
          <p className="text-sm opacity-70">
            {total.toLocaleString()} matching schemes · Hidden and deleted schemes are also removed from AI Assistant & RAG search.
          </p>
        </div>
        <button type="button" className="btn-primary text-sm" onClick={openAdd}>
          <Plus size={16} /> Add Scheme
        </button>
      </div>

      {/* Filters */}
      <div className="glass grid gap-3 p-4 md:grid-cols-4">
        <div className="relative md:col-span-2">
          <Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" />
          <input
            className="field ps-9"
            type="search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            placeholder="Search by name, ID, state, or category..."
          />
        </div>

        <select
          className="field"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All Categories</option>
          {facets.categories.map((c) => (
            <option key={c} value={c}>
              {formatCategory(c)}
            </option>
          ))}
        </select>

        <div className="grid grid-cols-2 gap-2">
          <select
            className="field"
            value={stateFilter}
            onChange={(e) => {
              setStateFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All States</option>
            {facets.all_states.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>

          <select
            className="field"
            value={visibility}
            onChange={(e) => {
              setVisibility(e.target.value as "all" | "active" | "hidden");
              setPage(1);
            }}
          >
            <option value="all">All</option>
            <option value="active">Visible</option>
            <option value="hidden">Hidden</option>
          </select>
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

      {/* Table */}
      <div className="glass overflow-hidden">
        {status === "loading" && !items.length ? (
          <div className="space-y-3 p-6">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="skeleton h-10" />
            ))}
          </div>
        ) : !items.length ? (
          <p className="p-10 text-center text-sm opacity-65">No schemes match your current filters.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase opacity-70 dark:border-white/10 dark:bg-white/5">
                <tr>
                  <th className="px-4 py-3">Scheme</th>
                  <th className="px-4 py-3">State / Level</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Views</th>
                  <th className="px-4 py-3">Visibility</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-white/10">
                {items.map((s) => (
                  <tr key={s.id} className={s.is_hidden ? "opacity-60" : ""}>
                    <td className="px-4 py-3">
                      <p className="max-w-xs truncate font-semibold" title={s.name}>
                        {s.name}
                      </p>
                      <p className="font-mono text-[11px] opacity-55">
                        {s.id}
                        {s.is_custom && (
                          <span className="ml-2 rounded bg-saffron/20 px-1.5 py-0.5 font-sans font-bold text-ink dark:text-saffron">
                            Custom
                          </span>
                        )}
                      </p>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <p>{s.state}</p>
                      <p className="text-xs opacity-60">{s.level}</p>
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">{formatCategory(s.category)}</td>
                    <td className="px-4 py-3 font-semibold">{s.view_count}</td>
                    <td className="px-4 py-3">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                          s.is_hidden
                            ? "bg-slate-200 text-slate-700 dark:bg-white/10 dark:text-slate-300"
                            : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                        }`}
                      >
                        {s.is_hidden ? "Hidden" : "Visible"}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          type="button"
                          className="btn-ghost !px-2 !py-1.5 text-xs"
                          onClick={() => openEdit(s)}
                          title="Edit scheme"
                        >
                          <Pencil size={14} />
                        </button>
                        <button
                          type="button"
                          className="btn-ghost !px-2 !py-1.5 text-xs"
                          disabled={busyId === s.id}
                          onClick={() => toggleVisibility(s)}
                          title={s.is_hidden ? "Show scheme" : "Hide scheme"}
                        >
                          {s.is_hidden ? <Eye size={14} /> : <EyeOff size={14} />}
                        </button>
                        <button
                          type="button"
                          className="btn-ghost !border-rose-300 !px-2 !py-1.5 text-xs text-rose-600 hover:!bg-rose-50 dark:!border-rose-500/30 dark:text-rose-400 dark:hover:!bg-rose-500/15"
                          onClick={() => setDeleteTarget(s)}
                          title="Delete scheme"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          className="btn-ghost !py-1.5 text-sm"
          disabled={page <= 1}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
        >
          Previous
        </button>
        <span className="text-sm opacity-75">
          Page <b>{page}</b> of <b>{totalPages}</b> ({total.toLocaleString()} total)
        </span>
        <button
          type="button"
          className="btn-ghost !py-1.5 text-sm"
          disabled={page >= totalPages}
          onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
        >
          Next
        </button>
      </div>

      {/* Add / Edit Modal */}
      <AnimatePresence>
        {modalOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4 backdrop-blur-xs"
          >
            <motion.form
              initial={{ scale: 0.96, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.96, opacity: 0 }}
              onSubmit={handleSave}
              className="glass max-h-[90vh] w-full max-w-2xl overflow-y-auto p-6 space-y-4"
            >
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">{editing ? "Edit Scheme" : "Add New Scheme"}</h2>
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-lg p-1.5 hover:bg-slate-100 dark:hover:bg-white/10"
                >
                  <X size={18} />
                </button>
              </div>

              {formError && (
                <p role="alert" className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-500/15 dark:text-rose-200">
                  {formError}
                </p>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="sm:col-span-2">
                  <span className="mb-1 block text-xs font-semibold">Scheme Name *</span>
                  <input
                    className="field"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    required
                  />
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">Level *</span>
                  <select
                    className="field"
                    value={form.level}
                    onChange={(e) =>
                      setForm({ ...form, level: e.target.value as SchemeFormState["level"] })
                    }
                  >
                    <option value="State">State</option>
                    <option value="Central">Central</option>
                    <option value="Union Territory">Union Territory</option>
                  </select>
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">State / UT *</span>
                  <input
                    className="field"
                    value={form.state}
                    onChange={(e) => setForm({ ...form, state: e.target.value })}
                    required
                  />
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">Category *</span>
                  <input
                    className="field"
                    value={form.category}
                    onChange={(e) => setForm({ ...form, category: e.target.value })}
                    required
                  />
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">Verification Status</span>
                  <select
                    className="field"
                    value={form.verification_status}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        verification_status: e.target.value as SchemeFormState["verification_status"],
                      })
                    }
                  >
                    <option value="needs_verification">Needs Verification</option>
                    <option value="verified">Verified</option>
                    <option value="demo">Demo</option>
                  </select>
                </label>

                <label className="sm:col-span-2">
                  <span className="mb-1 block text-xs font-semibold">Summary *</span>
                  <textarea
                    className="field min-h-[80px]"
                    value={form.summary}
                    onChange={(e) => setForm({ ...form, summary: e.target.value })}
                    required
                  />
                </label>

                <label className="sm:col-span-2">
                  <span className="mb-1 block text-xs font-semibold">Benefit</span>
                  <input
                    className="field"
                    value={form.benefit}
                    onChange={(e) => setForm({ ...form, benefit: e.target.value })}
                  />
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">Official URL</span>
                  <input
                    className="field"
                    type="url"
                    value={form.official_url}
                    onChange={(e) => setForm({ ...form, official_url: e.target.value })}
                    placeholder="https://..."
                  />
                </label>

                <label>
                  <span className="mb-1 block text-xs font-semibold">Apply URL</span>
                  <input
                    className="field"
                    type="url"
                    value={form.apply_url}
                    onChange={(e) => setForm({ ...form, apply_url: e.target.value })}
                    placeholder="https://..."
                  />
                </label>

                <label className="sm:col-span-2">
                  <span className="mb-1 block text-xs font-semibold">Eligibility Text (also indexed for AI search)</span>
                  <textarea
                    className="field min-h-[70px]"
                    value={form.eligibility_text}
                    onChange={(e) => setForm({ ...form, eligibility_text: e.target.value })}
                  />
                </label>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" className="btn-ghost" onClick={() => setModalOpen(false)}>
                  Cancel
                </button>
                <button type="submit" disabled={saving} className="btn-primary">
                  {saving ? "Saving..." : editing ? "Save Changes" : "Create Scheme"}
                </button>
              </div>
            </motion.form>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {deleteTarget && (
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
              className="glass w-full max-w-md space-y-4 p-6"
            >
              <h2 className="text-lg font-bold text-rose-600 dark:text-rose-400">Delete Scheme?</h2>
              <p className="text-sm opacity-85">
                Are you sure you want to delete <b>{deleteTarget.name}</b>? It will be removed from the public catalog, AI Assistant, and RAG search immediately. Existing user applications for this scheme will remain readable.
              </p>
              <div className="flex justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={() => setDeleteTarget(null)}>
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={deleting}
                  onClick={confirmDelete}
                  className="btn bg-rose-600 text-white hover:bg-rose-700"
                >
                  {deleting ? "Deleting..." : "Confirm Delete"}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
