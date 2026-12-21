import { ExternalLink, FileText, Info } from "lucide-react";
import { useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { LoadState, SchemePicker, useSchemeSelection } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { organizeSchemeDocuments } from "../utils/documentHelpers";
import { resolvePortalLinks } from "../utils/portalLinks";

export default function Checklist() {
  const { t, lang, pickLocalized } = useApp();
  const isTe = lang === "te";
  const [params, setParams] = useSearchParams();
  const { scheme, options, query, setQuery, state, reload } = useSchemeSelection(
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
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-saffron/15 text-saffron">
              <FileText size={22} />
            </span>
            <div>
              <h1 className="text-xl font-bold">
                {isTe ? "అవసరమైన పత్రాలు (Required Documents)" : "Required Documents"}
              </h1>
              <p className="mt-1 text-sm opacity-75">
                {isTe
                  ? "అవసరమైన పత్రాలను చూడటానికి దయచేసి ముందుగా మీకు కావలసిన పథకాన్ని ఎంచుకోండి."
                  : "Select a preferred scheme to view its required documents."}
              </p>
            </div>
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

  const totalDocs = docGroups.required.length + docGroups.conditional.length;
  const portal = resolvePortalLinks(scheme);
  const officialUrl = portal.mode === "online" ? portal.applyUrl : null;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <SchemePicker
        scheme={scheme}
        options={options}
        query={query}
        onQuery={setQuery}
        onSelect={(id) => setParams({ scheme: id })}
      />

      <section className="glass space-y-5 p-5">
        <div className="flex items-start gap-3">
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-saffron/15 text-saffron">
            <FileText size={22} />
          </span>
          <div>
            <h1 className="text-xl font-bold">
              {isTe ? "అవసరమైన పత్రాలు (Required Documents)" : "Required Documents"}
            </h1>
            <p className="text-sm opacity-70">{pickLocalized(scheme, "name")}</p>
          </div>
        </div>

        <p className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs opacity-85 dark:border-white/10 dark:bg-white/5">
          <Info size={15} className="mt-0.5 shrink-0 text-saffron" />
          <span>
            {isTe
              ? "ఇది చదవడానికి మాత్రమే జాబితా. ఇక్కడ ఎటువంటి పత్రాలను అప్‌లోడ్ చేయాల్సిన అవసరం లేదు — దరఖాస్తు చేసేటప్పుడు వీటిని అధికారిక పోర్టల్ కోసం సిద్ధంగా ఉంచుకోండి."
              : "This is a read-only checklist. No document uploads are needed here — keep these ready when applying on the official portal."}
          </span>
        </p>

        {totalDocs === 0 ? (
          <p className="rounded-xl bg-amber-400/15 p-4 text-sm">{t("noDocsListed")}</p>
        ) : (
          <div className="space-y-5">
            {docGroups.required.length > 0 && (
              <div className="space-y-2">
                <h2 className="text-xs font-bold uppercase tracking-wide opacity-70">
                  {isTe ? "తప్పనిసరి (Required)" : "Required"}
                </h2>
                <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 px-3 dark:divide-white/10 dark:border-white/10">
                  {docGroups.required.map((g) => (
                    <li key={g.canonicalKey} className="py-3">
                      <p className="font-semibold">{g.displayName}</p>
                      {g.isAlternative && g.alternativeOptions && (
                        <p className="mt-0.5 text-xs font-medium text-saffron">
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
              <div className="space-y-2">
                <h2 className="text-xs font-bold uppercase tracking-wide opacity-70">
                  {isTe ? "వర్తిస్తే మాత్రమే (Only if applicable)" : "Only if applicable"}
                </h2>
                <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 px-3 dark:divide-white/10 dark:border-white/10">
                  {docGroups.conditional.map((g) => (
                    <li key={g.canonicalKey} className="flex flex-wrap items-start justify-between gap-2 py-3">
                      <div>
                        <p className="font-semibold">{g.displayName}</p>
                        {g.conditionalHint && (
                          <p className="text-xs opacity-65">
                            {isTe ? g.conditionalHintTe : g.conditionalHint}
                          </p>
                        )}
                      </div>
                      <span className="rounded-full bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-700 dark:text-amber-300">
                        {isTe ? "వర్తిస్తే మాత్రమే" : "Only if applicable"}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap gap-2 pt-2">
          <Link to={`/apply?scheme=${encodeURIComponent(scheme.id)}`} className="btn-primary text-sm">
            {t("details")}
          </Link>
          {officialUrl && (
            <a
              href={officialUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="btn-ghost text-sm"
            >
              {isTe ? "ఇప్పుడే దరఖాస్తు చేయండి" : "Apply Now"} <ExternalLink size={14} />
            </a>
          )}
        </div>
      </section>
    </div>
  );
}
