import { motion } from "framer-motion";
import { CheckCircle2, Circle, Upload } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Confetti, LoadState, Ring, SchemePicker, useSchemeSelection } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";

export default function Checklist() {
  const { t, pickLocalized, uploads, setUploads } = useApp();
  const [params, setParams] = useSearchParams();
  const { scheme, options, query, setQuery, state, reload } = useSchemeSelection(params.get("scheme"));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [party, setParty] = useState(false);

  if (state !== "ready" && !scheme) return <LoadState state={state} retry={reload} />;
  if (!scheme) return <p className="glass p-8 text-center">{t("empty")}</p>;
  const totalDocs = scheme.documents.length;
  const done = scheme.documents.filter((d) => uploads[d.id]).length;
  const percent = totalDocs ? Math.round((done / totalDocs) * 100) : 0;

  async function upload(id: string, input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    setError("");
    setBusy(id);
    try {
      await api.validateDocument(file);
      setUploads((all) => ({ ...all, [id]: file.name }));
      const complete = totalDocs > 0 && scheme!.documents.every((d) => d.id === id || uploads[d.id]);
      if (complete) {
        setParty(true);
        setTimeout(() => setParty(false), 3500);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t("retry"));
    } finally {
      setBusy("");
    }
  }

  const remove = (ids: string[]) =>
    setUploads((all) => Object.fromEntries(Object.entries(all).filter(([key]) => !ids.includes(key))));

  return (
    <div className="mx-auto max-w-2xl">
      {party && <Confetti />}
      <SchemePicker
        scheme={scheme}
        options={options}
        query={query}
        onQuery={setQuery}
        onSelect={(id) => setParams({ scheme: id })}
      />
      <section className="glass p-5">
        <div className="mb-4 flex items-center gap-4">
          <Ring percent={percent} size={84} label={`${percent}%`} />
          <div>
            <h1 className="text-xl font-bold">{t("checklist")}</h1>
            <p className="text-sm opacity-70">
              {totalDocs === 0
                ? "0 / 0"
                : percent === 100
                  ? t("complete")
                  : `${done} / ${totalDocs}`}
            </p>
          </div>
        </div>
        {error && <p role="alert" className="mb-3 text-sm text-rose-500">{error}</p>}
        {totalDocs === 0 ? (
          <p className="rounded-xl bg-amber-400/15 p-4 text-sm">{t("noDocsListed")}</p>
        ) : (
          <ul className="divide-y divide-slate-200 dark:divide-white/10">
            {scheme.documents.map((d) => (
              <motion.li layout key={d.id} className="flex flex-wrap items-center gap-3 py-3">
                {uploads[d.id] ? <CheckCircle2 className="text-emerald-brand" /> : <Circle className="opacity-30" />}
                <div className="mr-auto min-w-0">
                  <p className="font-semibold">{pickLocalized(d, "name")}</p>
                  <p className="truncate text-xs opacity-60">
                    {uploads[d.id] ? `${uploads[d.id]} · ${t("provided")}` : t("missing")}
                  </p>
                </div>
                {uploads[d.id] ? (
                  <button className="btn-ghost text-sm" onClick={() => remove([d.id])}>{t("remove")}</button>
                ) : (
                  <label className="btn-ghost text-sm focus-within:outline-2 focus-within:outline-saffron">
                    <Upload size={15} /> {busy === d.id ? "…" : t("upload")}
                    <input type="file" accept="application/pdf" className="sr-only" disabled={!!busy}
                      onChange={(e) => upload(d.id, e.target)} />
                  </label>
                )}
              </motion.li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs opacity-60">{t("privacy")}</p>
        {totalDocs > 0 && (
          <button className="btn-ghost mt-3 text-sm" onClick={() => remove(scheme.documents.map((d) => d.id))}>{t("reset")}</button>
        )}
      </section>
    </div>
  );
}
