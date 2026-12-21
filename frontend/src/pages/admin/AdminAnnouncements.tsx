import { Megaphone, Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../../services/api";
import type { AnnouncementItem } from "../../types";

interface AnnouncementForm {
  title_en: string;
  title_te: string;
  body_en: string;
  body_te: string;
  is_active: boolean;
}

const EMPTY_FORM: AnnouncementForm = {
  title_en: "",
  title_te: "",
  body_en: "",
  body_te: "",
  is_active: true,
};

export default function AdminAnnouncements() {
  const [items, setItems] = useState<AnnouncementItem[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AnnouncementItem | null>(null);
  const [form, setForm] = useState<AnnouncementForm>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      setItems(await api.adminAnnouncements());
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load announcements");
      setState("error");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setModalOpen(true);
  }

  function openEdit(item: AnnouncementItem) {
    setEditing(item);
    setForm({
      title_en: item.title_en,
      title_te: item.title_te || "",
      body_en: item.body_en,
      body_te: item.body_te || "",
      is_active: item.is_active,
    });
    setModalOpen(true);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!form.title_en.trim() || !form.body_en.trim()) {
      setError("English title and body are required.");
      return;
    }
    setSaving(true);
    setError("");
    const payload = {
      title_en: form.title_en.trim(),
      title_te: form.title_te.trim() || null,
      body_en: form.body_en.trim(),
      body_te: form.body_te.trim() || null,
      is_active: form.is_active,
    };
    try {
      if (editing) await api.adminUpdateAnnouncement(editing.id, payload);
      else await api.adminCreateAnnouncement(payload);
      setModalOpen(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save announcement");
    } finally {
      setSaving(false);
    }
  }

  async function remove(item: AnnouncementItem) {
    if (!window.confirm(`Delete "${item.title_en}"?`)) return;
    try {
      await api.adminDeleteAnnouncement(item.id);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete announcement");
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-extrabold">Announcements</h1><p className="text-sm opacity-70">Publish portal notices to citizens</p></div>
        <button type="button" className="btn-primary text-sm" onClick={openCreate}><Plus size={16} /> New Announcement</button>
      </div>
      {error && <div role="alert" className="glass border-rose-300 p-4 text-sm text-rose-700 dark:border-rose-500/40 dark:text-rose-300">{error}</div>}
      <div className="grid gap-4">
        {state === "loading" ? [0, 1].map((i) => <div key={i} className="skeleton h-36" />) : !items.length ? (
          <div className="glass p-10 text-center"><Megaphone className="mx-auto mb-3 opacity-40" /><p className="text-sm opacity-65">No announcements yet.</p></div>
        ) : items.map((item) => (
          <article key={item.id} className="glass p-5">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2"><h2 className="font-bold">{item.title_en}</h2><span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${item.is_active ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-slate-200/70 text-slate-700 dark:bg-white/10 dark:text-slate-300"}`}>{item.is_active ? "Active" : "Inactive"}</span></div>
                <p className="mt-2 text-sm opacity-75">{item.body_en}</p>
                {item.title_te && <p className="mt-3 border-t border-slate-200 pt-3 text-sm opacity-65 dark:border-white/10"><span className="font-semibold">Telugu: </span>{item.title_te} — {item.body_te}</p>}
                <p className="mt-3 text-xs opacity-50">Updated {new Date(item.updated_at).toLocaleString()}</p>
              </div>
              <div className="flex shrink-0 gap-1.5"><button type="button" className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => openEdit(item)}><Pencil size={14} /> Edit</button><button type="button" className="btn-ghost !px-2.5 !py-1.5 text-xs text-rose-600 dark:text-rose-400" onClick={() => remove(item)}><Trash2 size={14} /> Delete</button></div>
            </div>
          </article>
        ))}
      </div>
      {modalOpen && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && setModalOpen(false)}>
          <form onSubmit={save} className="glass max-h-[90vh] w-full max-w-2xl overflow-y-auto space-y-4 p-6">
            <h2 className="text-xl font-bold">{editing ? "Edit announcement" : "New announcement"}</h2>
            <div className="grid gap-4 md:grid-cols-2">
              <label className="block"><span className="mb-1 block text-sm font-medium">Title (English)</span><input className="field" value={form.title_en} onChange={(e) => setForm({ ...form, title_en: e.target.value })} required /></label>
              <label className="block"><span className="mb-1 block text-sm font-medium">Title (Telugu)</span><input className="field" value={form.title_te} onChange={(e) => setForm({ ...form, title_te: e.target.value })} /></label>
              <label className="block"><span className="mb-1 block text-sm font-medium">Body (English)</span><textarea className="field min-h-32 resize-y" value={form.body_en} onChange={(e) => setForm({ ...form, body_en: e.target.value })} required /></label>
              <label className="block"><span className="mb-1 block text-sm font-medium">Body (Telugu)</span><textarea className="field min-h-32 resize-y" value={form.body_te} onChange={(e) => setForm({ ...form, body_te: e.target.value })} /></label>
            </div>
            <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Active and visible to citizens</label>
            <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setModalOpen(false)}>Cancel</button><button type="submit" disabled={saving} className="btn-primary">{saving ? "Saving..." : "Save announcement"}</button></div>
          </form>
        </div>
      )}
    </div>
  );
}
