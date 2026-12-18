import { Download, ExternalLink, FileCheck2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LoadState } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { ApplicationStatus, SavedApplication } from "../types";
import { resolveSavedPortalLinks } from "../utils/portalLinks";

const STATUSES: ApplicationStatus[] = ["Submitted", "Under Review", "Approved", "Rejected"];

const statusColour: Record<ApplicationStatus, string> = {
  Submitted: "bg-sky-500/15 text-sky-700 dark:text-sky-300",
  "Under Review": "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  Approved: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  Rejected: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
};

export default function Applications() {
  const { t } = useApp();
  const [items, setItems] = useState<SavedApplication[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [updating, setUpdating] = useState<string>("");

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

  async function handleStatusChange(appId: string, status: ApplicationStatus) {
    setUpdating(appId);
    try {
      const updated = await api.updateApplicationStatus(appId, status);
      setItems((prev) => prev.map((item) => (item.application_id === appId ? updated : item)));
    } finally {
      setUpdating("");
    }
  }

  const statusLabel = (status: ApplicationStatus) => {
    if (status === "Submitted") return t("statusSubmitted");
    if (status === "Under Review") return t("statusUnderReview");
    if (status === "Approved") return t("statusApproved");
    return t("statusRejected");
  };

  if (state !== "ready") return <LoadState state={state} retry={load} />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">{t("applicationsNav")}</h1>
        <Link className="btn-primary text-sm" to="/apply-flow">{t("applyBtn")}</Link>
      </div>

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

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <label className="flex items-center gap-2 text-xs font-medium">
                    <span className="opacity-70">{t("demoStatusNote")}:</span>
                    <select
                      className="field !w-auto !py-1.5 text-xs"
                      value={app.status}
                      disabled={updating === app.application_id}
                      onChange={(e) => handleStatusChange(app.application_id, e.target.value as ApplicationStatus)}
                    >
                      {STATUSES.map((s) => (
                        <option key={s} value={s}>{statusLabel(s)}</option>
                      ))}
                    </select>
                  </label>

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
