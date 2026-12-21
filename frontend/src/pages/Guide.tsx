import { motion } from "framer-motion";
import { AlertTriangle, ArrowRight, Check, ExternalLink, HelpCircle, X } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, LoadState, SchemePicker, rise, stagger, useSchemeSelection } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { resolvePortalLinks } from "../utils/portalLinks";

export default function Guide() {
  const { t, pick, pickLocalized } = useApp();
  const [params, setParams] = useSearchParams();
  const { scheme, result, options, query, setQuery, state, reload } = useSchemeSelection(params.get("scheme"));

  if (state !== "ready" && !scheme) return <LoadState state={state} retry={reload} />;
  if (!scheme) return <p className="glass p-8 text-center">{t("empty")}</p>;
  const portal = resolvePortalLinks(scheme);
  const primaryUrl = portal.applyUrl ?? portal.myschemeUrl;
  const secondaryUrl = portal.applyUrl ? portal.myschemeUrl : null;
  const stepsList = portal.needsMyschemeHop
    ? [
        ...scheme.steps,
        {
          title: t("viewOnMyschemeApply"),
          title_te: t("viewOnMyschemeApply"),
          detail: t("myschemeHopStep"),
          detail_te: t("myschemeHopStep"),
        },
      ]
    : scheme.steps;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <SchemePicker
        scheme={scheme}
        options={options}
        query={query}
        onQuery={setQuery}
        onSelect={(id) => setParams({ scheme: id })}
      />

      <section className="glass p-5">
        <p className="mb-1 text-xs font-semibold text-saffron">{scheme.level} · {scheme.state}</p>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-xl font-bold">{pickLocalized(scheme, "name")}</h1>
          <Badge status={result?.status ?? "needs_verification"} />
        </div>
        <p className="mt-2 opacity-75">{pickLocalized(scheme, "summary")}</p>
        {pickLocalized(scheme, "benefit") && (
          <p className="mt-2 text-sm"><b>{t("benefit")}:</b> {pickLocalized(scheme, "benefit")}</p>
        )}

        <h2 className="mt-4 mb-2 font-bold">{t("conditions")}</h2>
        {result?.checks.length ? (
          <ul className="space-y-2 text-sm">
            {result.checks.map((c) => (
              <li key={c.rule_id} className="flex gap-2">
                {c.passed === null ? <HelpCircle size={18} className="shrink-0 text-amber-500" />
                  : c.passed ? <Check size={18} className="shrink-0 text-emerald-brand" />
                  : <X size={18} className="shrink-0 text-rose-500" />}
                <span>{pick({ condition: c.condition }, "condition")}
                  <span className="block text-xs opacity-50">{c.source_document}, p. {c.source_page}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="rounded-xl bg-amber-400/15 p-3 text-sm">{t("noRulesListed")}</p>
        )}

        <h2 className="mt-4 mb-2 font-bold">{t("checklist")}</h2>
        {scheme.documents.length ? (
          <ul className="list-inside list-disc text-sm">
            {scheme.documents.map((d) => <li key={d.id}>{pickLocalized(d, "name")}</li>)}
          </ul>
        ) : (
          <p className="text-sm opacity-75">{t("noDocsListed")}</p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          <Link className="btn-primary text-sm" to={`/apply-flow?scheme=${encodeURIComponent(scheme.id)}`}>
            {t("applyBtn")} <ArrowRight size={15} />
          </Link>
          <Link className="btn-ghost text-sm" to={`/documents?scheme=${encodeURIComponent(scheme.id)}`}>{t("upload")}</Link>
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

      <div className="flex flex-wrap gap-3">
        {primaryUrl ? (
          <a className="btn-primary flex-1" href={primaryUrl} target="_blank" rel="noopener noreferrer">
            {portal.applyUrl ? t("applyOnPortal") : t("viewOnMyschemeApply")} <ExternalLink size={16} />
          </a>
        ) : <p className="glass flex-1 p-4 text-sm">{t("noLink")}</p>}
        {secondaryUrl && (
          <a className="btn-ghost" href={secondaryUrl} target="_blank" rel="noopener noreferrer">
            {t("viewSchemeDetails")} <ExternalLink size={15} />
          </a>
        )}
      </div>
      <p className="flex gap-2 rounded-xl bg-amber-400/15 p-4 text-sm">
        <AlertTriangle size={18} className="shrink-0" /> {t("warning")}
      </p>
    </div>
  );
}
