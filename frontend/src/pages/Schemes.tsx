import { motion } from "framer-motion";
import {
  Briefcase,
  Building2,
  ExternalLink,
  FileText,
  GraduationCap,
  HeartPulse,
  Landmark,
  Search,
  Sprout,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, LoadState, TiltCard, stagger } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { CatalogFacets, Eligibility, Scheme } from "../types";
import { resolvePortalLinks } from "../utils/portalLinks";
import { resolveSchemeSearchQuery } from "../utils/schemeSearch";

const PAGE_SIZE = 24;

/** Pick a card icon from the scheme's category text. */
function categoryIcon(category: string): LucideIcon {
  const c = category.toLowerCase();
  if (/agri|farm|fisher|animal|dairy/.test(c)) return Sprout;
  if (/educ|scholar|student|skill/.test(c)) return GraduationCap;
  if (/health|medical|wellness/.test(c)) return HeartPulse;
  if (/hous|urban|rural|shelter/.test(c)) return Building2;
  if (/women|child|social|welfare/.test(c)) return Users;
  if (/business|employ|entrepren|labour|labor/.test(c)) return Briefcase;
  if (/pension|financ|bank|insur/.test(c)) return Wallet;
  return Landmark;
}

const levelStyle = (level: string) => {
  const l = level.toLowerCase();
  if (l.startsWith("central")) return "bg-india-green/10 text-india-green dark:bg-emerald-500/15 dark:text-emerald-300";
  if (l.startsWith("union")) return "bg-violet-500/10 text-violet-700 dark:bg-violet-400/15 dark:text-violet-300";
  return "bg-sky-500/10 text-sky-800 dark:bg-sky-400/15 dark:text-sky-300";
};

export default function Schemes() {
  const { t, lang, pickLocalized, profile } = useApp();
  const [params] = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [filter, setFilter] = useState({
    level: "",
    state: "",
    category: "",
    verification_status: "",
  });
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<Scheme[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [facets, setFacets] = useState<CatalogFacets>({
    levels: [],
    states: [],
    union_territories: [],
    all_states: [],
    categories: [],
    verification_statuses: [],
  });
  const [results, setResults] = useState<Record<string, Eligibility>>({});
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const activeRequest = ++requestId.current;
    setState("loading");
    try {
      const query = await resolveSchemeSearchQuery(search, lang);
      if (activeRequest !== requestId.current) return;
      const data = await api.browseSchemes({
        lang,
        q: query,
        q_native: lang === "en" ? undefined : search,
        level: filter.level,
        state: filter.state,
        category: filter.category,
        verification_status: filter.verification_status,
        page,
        page_size: PAGE_SIZE,
      });
      if (activeRequest !== requestId.current) return;
      setItems(data.items);
      setTotal(data.total);
      setTotalPages(data.total_pages);
      setFacets(data.facets);
      if (data.items.length) {
        const checks = await api.eligibility(profile, data.items.map((s) => s.id));
        if (activeRequest !== requestId.current) return;
        setResults(Object.fromEntries(checks.map((c) => [c.scheme_id, c])));
      } else {
        setResults({});
      }
      setState("ready");
    } catch {
      if (activeRequest === requestId.current) setState("error");
    }
  }, [lang, search, filter, page, profile]);

  useEffect(() => {
    const timer = setTimeout(load, search ? 200 : 0);
    return () => {
      clearTimeout(timer);
      requestId.current += 1;
    };
  }, [load, search]);

  const setFilterKey = (key: keyof typeof filter, value: string) => {
    setFilter((prev) => ({ ...prev, [key]: value }));
    setPage(1);
  };

  const formatCategory = (cat: string) =>
    cat.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  if (state === "error") return <LoadState state="error" retry={load} />;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-2xl font-bold">{t("schemes")}</h1>
        <p className="text-sm text-slate-600 dark:text-slate-300">{total.toLocaleString()} {t("matchingCountLabel")}</p>
      </div>

      <div className="mb-4 relative">
        <Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" />
        <input
          className="field ps-9"
          type="search"
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1); }}
          placeholder={t("searchSchemes")}
          aria-label={t("searchSchemes")}
        />
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <label className="text-sm font-medium">
          {t("level")}
          <select className="field mt-1" value={filter.level} onChange={(e) => setFilterKey("level", e.target.value)}>
            <option value="">{t("all")}</option>
            {facets.levels.map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>

        <label className="text-sm font-medium">
          {t("state")} / UT
          <select className="field mt-1" value={filter.state} onChange={(e) => setFilterKey("state", e.target.value)}>
            <option value="">{t("all")}</option>
            {facets.all_states.includes("All India") && <option value="All India">All India (Central)</option>}
            {!!facets.states.length && (
              <optgroup label="States">
                {facets.states.map((v) => <option key={v} value={v}>{v}</option>)}
              </optgroup>
            )}
            {!!facets.union_territories.length && (
              <optgroup label="Union Territories">
                {facets.union_territories.map((v) => <option key={v} value={v}>{v}</option>)}
              </optgroup>
            )}
          </select>
        </label>

        <label className="text-sm font-medium">
          {t("topic")}
          <select className="field mt-1" value={filter.category} onChange={(e) => setFilterKey("category", e.target.value)}>
            <option value="">{t("all")}</option>
            {facets.categories.map((v) => <option key={v} value={v}>{formatCategory(v)}</option>)}
          </select>
        </label>

        <label className="text-sm font-medium">
          {t("verificationStatus")}
          <select className="field mt-1" value={filter.verification_status}
            onChange={(e) => setFilterKey("verification_status", e.target.value)}>
            <option value="">{t("all")}</option>
            {facets.verification_statuses.map((v) => (
              <option key={v} value={v}>
                {v === "needs_verification" ? t("needs_verification") : v === "verified" ? t("verified") : v}
              </option>
            ))}
          </select>
        </label>
      </div>

      {state === "loading" && !items.length ? (
        <LoadState state="loading" retry={load} />
      ) : !items.length ? (
        <p className="glass p-8 text-center opacity-70">{t("empty")}</p>
      ) : (
        <>
          <motion.div
            key={`${page}-${search}-${JSON.stringify(filter)}`}
            variants={stagger}
            initial="hidden"
            animate="show"
            className="grid gap-4 md:grid-cols-2 lg:grid-cols-3"
          >
            {items.map((s) => {
              const result = results[s.id];
              const badgeStatus = result?.status ?? "needs_verification";
              const portal = resolvePortalLinks(s);
              const primaryUrl = portal.applyUrl ?? portal.myschemeUrl;
              const Icon = categoryIcon(s.category);
              return (
                <TiltCard key={s.id} className="flex flex-col gap-3">
                  <div className="flex items-start gap-3">
                    <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-saffron/15 text-saffron">
                      <Icon size={22} />
                    </span>
                    <div className="min-w-0">
                      <div className="mb-1 flex flex-wrap items-center gap-1.5 text-xs font-semibold">
                        <span className={`rounded-full px-2 py-0.5 ${levelStyle(s.level)}`}>{s.level}</span>
                        <span className="text-slate-600 dark:text-slate-300">{s.state}</span>
                        <span className="text-saffron">· {formatCategory(s.category)}</span>
                      </div>
                      <h2 className="line-clamp-3 break-words font-bold">{pickLocalized(s, "name")}</h2>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge status={badgeStatus} />
                  </div>
                  <p className="line-clamp-3 break-words text-sm text-slate-600 dark:text-slate-300">{pickLocalized(s, "summary")}</p>
                  {pickLocalized(s, "benefit") && (
                    <p className="line-clamp-2 break-words rounded-lg bg-india-green/5 p-2 text-sm dark:bg-white/5">
                      <b>{t("benefit")}:</b> {pickLocalized(s, "benefit")}
                    </p>
                  )}
                  <p className="flex items-center gap-1 text-xs opacity-60">
                    <FileText size={12} /> {s.documents.length} {t("docsNeeded")} · {t("source")}: {s.source_document}
                  </p>
                  <div className="mt-auto flex flex-wrap gap-2">
                    <Link to={`/apply-flow?scheme=${encodeURIComponent(s.id)}`} className="btn-primary text-sm">
                      {t("applyBtn")}
                    </Link>
                    <Link to={`/apply?scheme=${encodeURIComponent(s.id)}`} className="btn-ghost text-sm">
                      {t("details")}
                    </Link>
                    {primaryUrl && (
                      <a
                        className="btn-ghost text-sm"
                        href={primaryUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {portal.applyUrl ? t("applyOnPortal") : t("viewOnMyschemeApply")} <ExternalLink size={14} />
                      </a>
                    )}
                  </div>
                </TiltCard>
              );
            })}
          </motion.div>

          <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
            <button
              className="btn-ghost text-sm"
              disabled={page <= 1}
              onClick={() => { setPage((p) => Math.max(1, p - 1)); window.scrollTo(0, 0); }}
            >
              {t("previous")}
            </button>
            <span className="text-sm text-slate-600 dark:text-slate-300">
              {t("pageLabel")} {page} {t("ofLabel")} {totalPages} ({total.toLocaleString()} {t("totalLabel")})
            </span>
            <button
              className="btn-ghost text-sm"
              disabled={page >= totalPages}
              onClick={() => { setPage((p) => Math.min(totalPages, p + 1)); window.scrollTo(0, 0); }}
            >
              {t("nextPage")}
            </button>
          </div>
        </>
      )}
    </>
  );
}