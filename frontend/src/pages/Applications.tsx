import { BookmarkX, Download, ExternalLink, FileCheck2, MessageSquare } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LoadState } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { ApplicationStatus, SavedApplication } from "../types";
import { resolveActionButton, resolveSavedPortalLinks } from "../utils/portalLinks";

const statusColour: Record<ApplicationStatus, string> = {
  Submitted: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
  "Under Review": "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  Approved: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  Rejected: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
};

export default function Applications() {
  const { t, lang, savedSchemes, unsaveScheme } = useApp();
  const isTe = lang === "te";
  const [items, setItems] = useState<SavedApplication[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");

  const load = useCallback(async () => {
    setState("loading");
    try {
      setItems(await api.applications());
      setState("ready");
    } catch {
      setState("error");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const statusLabel = (status: ApplicationStatus) => {
    if (status === "Submitted") return t("statusSubmitted");
    if (status === "Under Review") return t("statusUnderReview");
    if (status === "Approved") return t("statusApproved");
    return t("statusRejected");
  };

  if (state !== "ready") return <LoadState state={state} retry={load} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">{t("applicationsNav")}</h1>
        <Link className="btn-primary text-sm" to="/schemes">{t("startApplying")}</Link>
      </div>

      {/* Saved / Preferred Schemes */}
      <section className="space-y-3">
        <h2 className="text-lg font-bold">
          {isTe ? `సేవ్ చేసిన పథకాలు (${savedSchemes.length})` : `Saved Schemes (${savedSchemes.length})`}
        </h2>
        {!savedSchemes.length ? (
          <p className="glass p-6 text-center text-sm opacity-70">
            {isTe
              ? "మీరు ఇంకా ఏ పథకాన్ని సేవ్ చేయలేదు. పథకాల పేజీలో 'సేవ్ చేయండి' క్లిక్ చేయండి."
              : "You haven't saved any preferred schemes yet. Click Save on any scheme to keep it here."}
          </p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {savedSchemes.map((s) => {
              const action = resolveActionButton(s);
              return (
                <article key={s.id} className="glass flex flex-col gap-3 p-4">
                  <div>
                    <p className="text-xs font-semibold text-saffron">
                      {s.level} · {s.state}
                    </p>
                    <h3 className="font-bold">{s.name}</h3>
                    <p className="mt-1 line-clamp-2 text-xs opacity-75">{s.summary}</p>
                  </div>
                  <div className="mt-auto flex flex-wrap gap-2">
                    <Link to={`/apply?scheme=${encodeURIComponent(s.id)}`} className="btn-ghost !py-1.5 text-xs">
                      {t("details")}
                    </Link>
                    <a
                      className="btn-primary !py-1.5 text-xs"
                      href={action.url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {isTe ? action.labelTe : action.labelEn} <ExternalLink size={13} />
                    </a>
                    <button
                      type="button"
                      onClick={() => unsaveScheme(s.id)}
                      className="btn-ghost !border-rose-300 !py-1.5 text-xs text-rose-600 hover:!bg-rose-50 dark:!border-rose-500/30 dark:text-rose-400"
                    >
                      <BookmarkX size={13} />
                      {isTe ? "తొలగించండి (Unsave)" : "Unsave"}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <h2 className="text-lg font-bold">
        {isTe ? "దరఖాస్తులు" : "Applications"}
      </h2>
      <p className="rounded-xl bg-amber-400/15 p-3 text-sm">{t("savedNote")}</p>

      {!items.length ? (
        <div className="glass p-8 text-center space-y-3">
          <FileCheck2 size={36} className="mx-auto opacity-50" />
          <p className="opacity-75">{t("noApplications")}</p>
          <Link className="btn-primary text-sm" to="/schemes">{t("startApplying")}</Link>
        </div>
      ) : (
        <div className="grid gap-4">
          {items.map((app) => {
            const links = resolveSavedPortalLinks(app.official_apply_url, app.myscheme_url);
            const primaryUrl = links.applyUrl ?? links.myschemeUrl;
            const secondaryUrl = links.applyUrl ? links.myschemeUrl : null;
            return (
              <article key={app.application_id} className="glass p-5 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold text-saffron">
                      {app.application_id} · {app.scheme_level} · {app.scheme_state}
                    </p>
                    <h2 className="text-lg font-bold">{app.scheme_name}</h2>
                    <p className="text-xs opacity-65">
                      {t("fullName")}: {app.applicant_name} · {t("dateLabel")}: {new Date(app.created_at).toLocaleDateString()}
                    </p>
                  </div>
                  <span className={`rounded-full px-3 py-1 text-xs font-bold ${statusColour[app.status]}`}>
                    {statusLabel(app.status)}
                  </span>
                </div>

                {app.admin_remark && (
                  <div className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm dark:border-white/10 dark:bg-white/5">
                    <MessageSquare size={15} className="mt-0.5 shrink-0 text-saffron" />
                    <div>
                      <p className="text-xs font-bold opacity-70">Admin Remark</p>
                      <p>{app.admin_remark}</p>
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <a
                    className="btn-ghost !py-1.5 text-xs"
                    href={api.applicationPdfUrl(app.application_id)}
                    download={`${app.application_id}.pdf`}
                  >
                    <Download size={14} /> {t("downloadPdf")}
                  </a>

                  {primaryUrl && (
                    <a
                      className="btn-primary !py-1.5 text-xs"
                      href={primaryUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {links.applyUrl ? t("applyOnPortal") : t("viewOnMyschemeApply")} <ExternalLink size={14} />
                    </a>
                  )}

                  {secondaryUrl && (
                    <a
                      className="btn-ghost !py-1.5 text-xs"
                      href={secondaryUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {t("viewSchemeDetails")} <ExternalLink size={13} />
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
