import { motion } from "framer-motion";
import { AlertTriangle, Bookmark, BookmarkCheck, ExternalLink, FileText } from "lucide-react";
import { useMemo } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import EligibilityPanel from "../components/EligibilityPanel";
import { Badge, LoadState, SchemePicker, rise, stagger, useSchemeSelection } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import { organizeSchemeDocuments } from "../utils/documentHelpers";
import { resolveActionButton, resolvePortalLinks } from "../utils/portalLinks";

export default function Guide() {
  const { t, lang, pickLocalized, savedSchemes, toggleSavedScheme } = useApp();
  const { user } = useAuth();
  const isTe = lang === "te";
  const navigate = useNavigate();
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const { scheme, result, options, query, setQuery, state, reload } = useSchemeSelection(
    params.get("scheme"),
    true,
  );

  const docGroups = useMemo(
    () => (scheme ? organizeSchemeDocuments(scheme) : { required: [], conditional: [] }),
    [scheme],
  );

  if (state !== "ready" && params.get("scheme") && !scheme) {
    return <LoadState state={state} retry={reload} />;
  }
  if (!scheme) {
    return (
      <div className="mx-auto max-w-2xl space-y-4">
        <section className="glass space-y-4 p-6">
          <div>
            <h1 className="text-2xl font-bold">{t("guide")}</h1>
            <p className="mt-1 text-sm opacity-75">
              {isTe
                ? "దరఖాస్తు దశలను, అర్హతను మరియు అవసరమైన పత్రాలను చూడటానికి దయచేసి ఒక పథకాన్ని ఎంచుకోండి."
                : "Select a scheme to view its how-to-apply steps, eligibility, and required documents."}
            </p>
          </div>
          <div className="space-y-2">
            <input
              className="field"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("searchSchemes")}
              aria-label={t("searchSchemes")}
            />
            <label className="block text-sm font-medium">
              {t("chooseScheme")}
              <select
                className="field mt-1"
                value=""
                onChange={(e) => {
                  if (e.target.value) setParams({ scheme: e.target.value });
                }}
              >
                <option value="">{isTe ? "పథకాన్ని ఎంచుకోండి…" : "Select a scheme…"}</option>
                {options.map((s) => (
                  <option key={s.id} value={s.id}>
                    {pickLocalized(s, "name")} ({s.level} · {s.state})
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="pt-1">
            <Link to="/schemes" className="btn-ghost text-sm">
              {isTe ? "అర్హమైన పథకాలను చూడండి →" : "Browse eligible schemes →"}
            </Link>
          </div>
        </section>
      </div>
    );
  }
  const portal = resolvePortalLinks(scheme);
  const action = resolveActionButton(scheme);
  const stepsList = scheme.steps;

  const hasDocs = docGroups.required.length > 0 || docGroups.conditional.length > 0;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <SchemePicker
        scheme={scheme}
        options={options}
        query={query}
        onQuery={setQuery}
        onSelect={(id) => setParams({ scheme: id })}
      />

      <section className="glass space-y-4 p-5">
        <div>
          <p className="mb-1 text-xs font-semibold text-saffron">{scheme.level} · {scheme.state}</p>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h1 className="text-xl font-bold">{pickLocalized(scheme, "name")}</h1>
            <Badge status={result?.status ?? "needs_verification"} />
          </div>
          <p className="mt-2 opacity-75">{pickLocalized(scheme, "summary")}</p>
          {pickLocalized(scheme, "benefit") && (
            <p className="mt-2 rounded-lg bg-india-green/5 p-3 text-sm dark:bg-white/5">
              <b>{t("benefit")}:</b> {pickLocalized(scheme, "benefit")}
            </p>
          )}
        </div>

        <EligibilityPanel scheme={scheme} result={result} onProfileSaved={reload} />

        {/* Read-only Required Documents list */}
        <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-white/10">
          <h2 className="flex items-center gap-2 font-bold">
            <FileText size={17} className="text-saffron" />
            {isTe ? "అవసరమైన పత్రాలు (Read-only)" : "Required Documents"}
          </h2>

          {!hasDocs ? (
            <p className="text-sm opacity-75">{t("noDocsListed")}</p>
          ) : (
            <div className="space-y-3">
              {docGroups.required.length > 0 && (
                <div>
                  <p className="mb-1.5 text-xs font-bold uppercase tracking-wide opacity-65">
                    {isTe ? "తప్పనిసరి (Required)" : "Required"}
                  </p>
                  <ul className="space-y-1.5 text-sm">
                    {docGroups.required.map((g) => (
                      <li key={g.canonicalKey} className="rounded-lg border border-slate-200 px-3 py-2 dark:border-white/10">
                        <p className="font-medium">{g.displayName}</p>
                        {g.isAlternative && g.alternativeOptions && (
                          <p className="text-xs text-saffron">
                            {isTe ? "వీటిలో ఏదైనా ఒకటి: " : "Any one of these: "}
                            {g.alternativeOptions.join(" / ")}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {docGroups.conditional.length > 0 && (
                <div>
                  <p className="mb-1.5 text-xs font-bold uppercase tracking-wide opacity-65">
                    {isTe ? "వర్తిస్తే మాత్రమే (Only if applicable)" : "Only if applicable"}
                  </p>
                  <ul className="space-y-1.5 text-sm">
                    {docGroups.conditional.map((g) => (
                      <li key={g.canonicalKey} className="rounded-lg border border-slate-200 px-3 py-2 dark:border-white/10">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-medium">{g.displayName}</p>
                          <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] font-bold text-amber-700 dark:text-amber-300">
                            {isTe ? "వర్తిస్తే మాత్రమే" : "Only if applicable"}
                          </span>
                        </div>
                        {g.conditionalHint && (
                          <p className="text-xs opacity-65">
                            {isTe ? g.conditionalHintTe : g.conditionalHint}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          {user ? (
            <a
              className="btn-primary text-sm"
              href={action.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              {isTe ? action.labelTe : action.labelEn} <ExternalLink size={15} />
            </a>
          ) : (
            <button
              type="button"
              className="btn-primary text-sm"
              onClick={() => navigate("/login", { state: { from: location } })}
            >
              {isTe ? "దరఖాస్తు చేయడానికి లాగిన్ చేయండి" : "Log in to Apply Now"} <ExternalLink size={15} />
            </button>
          )}
          <button
            type="button"
            onClick={() => toggleSavedScheme(scheme)}
            className={`btn-ghost text-sm ${
              savedSchemes.some((item) => item.id === scheme.id)
                ? "!border-saffron bg-saffron/10 text-ink dark:text-saffron"
                : ""
            }`}
          >
            {savedSchemes.some((item) => item.id === scheme.id) ? (
              <BookmarkCheck size={15} />
            ) : (
              <Bookmark size={15} />
            )}
            {savedSchemes.some((item) => item.id === scheme.id)
              ? isTe
                ? "సేవ్ అయింది"
                : "Saved"
              : isTe
                ? "సేవ్ చేయండి"
                : "Save"}
          </button>
          {portal.mode === "offline" && (
            <span className="rounded-xl bg-amber-400/15 px-3 py-1.5 text-xs font-bold text-amber-900 dark:text-amber-100">
              {isTe ? "ఆఫ్‌లైన్ దశలు క్రింద ఉన్నాయి" : "Offline steps shown below"}
            </span>
          )}
        </div>
      </section>

      <section className="glass p-5">
        <h2 className="mb-4 font-bold">{t("steps")}</h2>
        {stepsList.length ? (
          <motion.ol key={scheme.id} variants={stagger} initial="hidden" animate="show">
            {stepsList.map((step, i) => (
              <motion.li variants={rise} key={`${step.title}-${i}`} className="relative flex gap-4 pb-6 last:pb-0">
                {i < stepsList.length - 1 && (
                  <motion.span initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ delay: 0.2 + i * 0.15 }}
                    className="absolute top-9 bottom-0 left-[17px] w-0.5 origin-top bg-gradient-to-b from-saffron to-emerald-brand" />
                )}
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-saffron font-bold text-navy">{i + 1}</span>
                <div>
                  <p className="font-semibold">{step.title}</p>
                  <p className="text-sm opacity-70">{step.detail}</p>
                </div>
              </motion.li>
            ))}
          </motion.ol>
        ) : (
          <p className="text-sm opacity-75">{t("noRulesListed")}</p>
        )}
      </section>

      {(portal.mode === "online" && portal.applyUrl) ||
      portal.mode === "offline" ||
      portal.guidelinePdfUrl ? (
        <div className="flex flex-wrap gap-3">
          {portal.mode === "online" && portal.applyUrl ? (
            <a
              className="btn-primary flex-1"
              href={portal.applyUrl}
              target="_blank"
              rel="noopener noreferrer"
            >
              {isTe ? "ఇప్పుడే దరఖాస్తు చేయండి" : "Apply Now"} <ExternalLink size={16} />
            </a>
          ) : portal.mode === "offline" ? (
            <div className="glass flex-1 border-amber-300 bg-amber-50/70 p-4 text-sm dark:border-amber-400/30 dark:bg-amber-400/15">
              <p className="font-bold text-ink dark:text-white">
                {isTe ? "ఆఫ్‌లైన్‌లో దరఖాస్తు చేయండి" : "Apply offline"}
              </p>
              <p className="mt-1 text-xs opacity-85">
                {isTe
                  ? "ఈ పథకానికి ఆన్‌లైన్ దరఖాస్తు లింక్ లేదు. పై దరఖాస్తు దశలలో ఉన్న సంబంధిత కార్యాలయాన్ని సందర్శించండి."
                  : "This scheme requires offline submission. Follow the application steps above and visit the concerned office listed in the scheme data."}
              </p>
            </div>
          ) : null}
          {portal.guidelinePdfUrl && (
            <a className="btn-ghost" href={portal.guidelinePdfUrl} target="_blank" rel="noopener noreferrer">
              {isTe ? "అధికారిక మార్గదర్శకాలు (PDF)" : "Official guideline (PDF)"} <ExternalLink size={15} />
            </a>
          )}
        </div>
      ) : null}
      <p className="flex gap-2 rounded-xl bg-amber-400/15 p-4 text-sm">
        <AlertTriangle size={18} className="shrink-0" /> {t("warning")}
      </p>
    </div>
  );
}
