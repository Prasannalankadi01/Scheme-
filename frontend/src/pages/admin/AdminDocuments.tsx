import { ExternalLink, Search } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../../services/api";
import type { DocumentStatus, StoredDocument } from "../../types";

const STATUSES: DocumentStatus[] = ["Pending", "Verified", "Rejected"];

export default function AdminDocuments() {
  const [items, setItems] = useState<StoredDocument[]>([]);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<StoredDocument | null>(null);
  const [status, setStatus] = useState<DocumentStatus>("Pending");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      setItems(await api.adminDocuments({ q: q.trim() || undefined, status: statusFilter || undefined }));
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents");
      setState("error");
    }
  }, [q, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(load, q ? 200 : 0);
    return () => clearTimeout(timer);
  }, [load, q]);

  function openReview(doc: StoredDocument) {
    setSelected(doc);
    setStatus(doc.status);
    setReason(doc.review_reason || "");
  }

  async function saveReview(e: FormEvent) {
    e.preventDefault();
    if (!selected) return;
    if (status === "Rejected" && !reason.trim()) {
      setError("A rejection reason is required.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await api.adminReviewDocument(selected.id, status, reason.trim() || undefined);
      setSelected(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not review document");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div><h1 className="text-2xl font-extrabold">Documents</h1><p className="text-sm opacity-70">{items.length} matching uploads</p></div>
      <div className="glass grid gap-3 p-4 md:grid-cols-[1fr_220px]">
        <div className="relative"><Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" /><input className="field ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search owner, document, filename, or scheme..." /></div>
        <select className="field" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}><option value="">All statuses</option>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      {error && <div role="alert" className="glass border-rose-300 p-4 text-sm text-rose-700 dark:border-rose-500/40 dark:text-rose-300">{error}</div>}
      <div className="glass overflow-x-auto">
        {state === "loading" && !items.length ? <div className="space-y-3 p-6">{[0, 1, 2].map((i) => <div key={i} className="skeleton h-14" />)}</div> : !items.length ? <p className="p-10 text-center text-sm opacity-65">No documents found.</p> : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase opacity-70 dark:border-white/10 dark:bg-white/5"><tr><th className="px-4 py-3">Document</th><th className="px-4 py-3">Owner</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Uploaded</th><th className="px-4 py-3 text-right">Actions</th></tr></thead>
            <tbody className="divide-y divide-slate-200 dark:divide-white/10">
              {items.map((doc) => (
                <tr key={doc.id}>
                  <td className="px-4 py-3"><p className="font-semibold">{doc.doc_label}</p><p className="max-w-[260px] truncate text-xs opacity-60">{doc.original_filename}</p></td>
                  <td className="px-4 py-3"><p className="font-medium">{doc.user_name || `User ${doc.user_id}`}</p><p className="text-xs opacity-60">{doc.user_contact || "No contact"}</p></td>
                  <td className="px-4 py-3"><span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold dark:bg-white/10">{doc.status}</span></td>
                  <td className="px-4 py-3 text-xs">{new Date(doc.created_at).toLocaleDateString()}</td>
                  <td className="px-4 py-3"><div className="flex justify-end gap-1.5"><a className="btn-ghost !px-2.5 !py-1.5 text-xs" href={api.documentFileUrl(doc.id)} target="_blank" rel="noreferrer"><ExternalLink size={14} /> View</a><button type="button" className="btn-ghost !px-2.5 !py-1.5 text-xs" onClick={() => openReview(doc)}>Review</button></div></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {selected && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onMouseDown={(e) => e.target === e.currentTarget && setSelected(null)}>
          <form onSubmit={saveReview} className="glass w-full max-w-lg space-y-4 p-6">
            <div><h2 className="text-xl font-bold">Review document</h2><p className="text-xs opacity-65">{selected.doc_label}</p></div>
            <label className="block"><span className="mb-1 block text-sm font-medium">Status</span><select className="field" value={status} onChange={(e) => setStatus(e.target.value as DocumentStatus)}>{STATUSES.map((s) => <option key={s}>{s}</option>)}</select></label>
            <label className="block"><span className="mb-1 block text-sm font-medium">Review reason</span><textarea className="field min-h-28 resize-y" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={status === "Rejected" ? "Explain why this document was rejected..." : "Optional note"} /></label>
            <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setSelected(null)}>Cancel</button><button type="submit" disabled={saving} className="btn-primary">{saving ? "Saving..." : "Save review"}</button></div>
          </form>
        </div>
      )}
    </div>
  );
}
