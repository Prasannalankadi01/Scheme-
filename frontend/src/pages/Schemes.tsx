import { motion } from "framer-motion";
import {
  Bookmark,
  BookmarkCheck,
  Briefcase,
  Building2,
  CheckCircle2,
  ExternalLink,
  FileText,
  GraduationCap,
  HeartPulse,
  HelpCircle,
  Landmark,
  Search,
  Sprout,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { LoadState, TiltCard, stagger } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { CatalogFacets, Eligibility, Profile, Scheme } from "../types";
import { analyzeEligibility } from "../utils/eligibilityHelpers";
import { resolveActionButton } from "../utils/portalLinks";
import { resolveSchemeSearchQuery } from "../utils/schemeSearch";

const PAGE_SIZE = 24;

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

function hasProfileInfo(profile: Profile): boolean {
  return Boolean(
    profile.state ||
      profile.age != null ||
      profile.occupation ||
      profile.annual_income != null ||
      profile.gender ||
      profile.category ||
      profile.disability_status,
  );
}

function buildMatchReason(
  scheme: Scheme,
  profile: Profile,
  result: Eligibility | undefined,
  isTe: boolean,
): string {
  const analysis = analyzeEligibility(scheme, profile, result ?? null);
  const matched = analysis.comparisons.filter((c) => c.outcome === "match");
  if (matched.length > 0) {
    const first = matched[0];
    return isTe ? `సరిపోలే నియమం: ${first.labelTe}` : `Matches: ${first.labelEn}`;
  }
  const reasons: string[] = [];
  if (scheme.level === "Central" || scheme.state === "All India") {
    reasons.push(isTe ? "అఖిల భారత (కేంద్ర) పథకం" : "Central scheme (All India)");
  } else if (profile.state && scheme.state.toLowerCase() === profile.state.toLowerCase()) {
    reasons.push(isTe ? `${profile.state} రాష్ట్ర పథకం` : `${profile.state} state scheme`);
  }
  if (profile.occupation && scheme.category.toLowerCase().includes(profile.occupation.toLowerCase().split("_")[0])) {
    reasons.push(isTe ? `మీ వృత్తికి సంబంధించింది` : `Relevant to your occupation`);
  }
  if (reasons.length > 0) return reasons.join(" · ");
  return isTe
    ? "అధికారిక నియమాలు పాక్షికంగా మాత్రమే ఉన్నాయి — వివరాలను తనిఖీ చేయండి"
    : "Some eligibility rules need verification";
}

function matchesUserStateOrCentral(scheme: Scheme, profile: Profile): boolean {
  if (!profile.state) return true;
  if (scheme.level === "Central" || scheme.state === "All India") return true;
  return scheme.state.toLowerCase() === profile.state.toLowerCase();
}

function occupationFilter(occupation: string | null): { category?: string; q?: string; labelEn: string; labelTe: string } | null {
  switch ((occupation || "").toLowerCase()) {
    case "farmer":
      return { category: "agriculture", labelEn: "Farmer", labelTe: "రైతు" };
    case "student":
      return { category: "education", labelEn: "Student", labelTe: "విద్యార్థి" };
    case "fisherman":
      return { q: "fisherman", labelEn: "Fisherman", labelTe: "మత్స్యకారుడు" };
    case "weaver":
      return { q: "weaver", labelEn: "Weaver", labelTe: "నేతన్న" };
    case "daily_wage":
      return { q: "worker", labelEn: "Daily wage worker", labelTe: "దినసరి కూలీ" };
    case "self_employed":
      return { category: "business", labelEn: "Self-employed", labelTe: "స్వయం ఉపాధి" };
    case "senior_citizen":
      return { category: "pension", labelEn: "Senior citizen", labelTe: "సీనియర్ సిటిజన్" };
    case "unemployed":
      return { category: "skills_employment", labelEn: "Unemployed", labelTe: "నిరుద్యోగి" };
    default:
      return null;
  }
}

export default function Schemes() {
  const { t, lang, pickLocalized, profile, savedSchemes, toggleSavedScheme } = useApp();
  const isTe = lang === "te";
  const profileActive = hasProfileInfo(profile);
  const occFilter = occupationFilter(profile.occupation);
  const [params] = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [showAll, setShowAll] = useState(false);
  const [filter, setFilter] = useState({
    level: "",
    state: "",
    category: "",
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
      const useProfileMatch = profileActive && !showAll;
      const effectiveCategory =
        filter.category || (useProfileMatch && !query ? occFilter?.category : undefined);
      const effectiveQuery =
        query || (useProfileMatch && !filter.category ? occFilter?.q : undefined);
      const effectiveState =
        filter.state || (useProfileMatch && profile.state ? profile.state : undefined);
      const data = await api.browseSchemes({
        lang,
        q: effectiveQuery,
        q_native: lang === "en" ? undefined : search,
        level: filter.level,
        state: effectiveState,
        include_central: Boolean(useProfileMatch && !filter.state && profile.state),
        category: effectiveCategory,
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
  }, [lang, search, filter, page, profile, profileActive, showAll, occFilter?.category, occFilter?.q]);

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

  // Filter using actual eligibility rules (central + user's state only when profile is set)
  const visibleItems = profileActive
    ? items.filter((s) => {
        if (!filter.state && !matchesUserStateOrCentral(s, profile)) return false;
        const analysis = analyzeEligibility(s, profile, results[s.id] ?? null);
        return analysis.outcome !== "not_eligible";
      })
    : items;

  const sortByApplyPriority = (list: Scheme[]) =>
    [...list].sort((a, b) => resolveActionButton(a).tier - resolveActionButton(b).tier);

  const eligibleSchemes = sortByApplyPriority(
    visibleItems.filter(
      (s) => analyzeEligibility(s, profile, results[s.id] ?? null).outcome === "likely_eligible",
    ),
  );
  const maybeSchemes = sortByApplyPriority(
    visibleItems.filter(
      (s) => analyzeEligibility(s, profile, results[s.id] ?? null).outcome !== "likely_eligible",
    ),
  );

  function renderCard(s: Scheme, isEligible: boolean) {
    const action = resolveActionButton(s);
    const Icon = categoryIcon(s.category);
    const reason = buildMatchReason(s, profile, results[s.id], isTe);
    const isSaved = savedSchemes.some((item) => item.id === s.id);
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
            <h3 className="line-clamp-3 break-words font-bold">{pickLocalized(s, "name")}</h3>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-bold ${
              isEligible
                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
            }`}
          >
            {isEligible ? <CheckCircle2 size={12} /> : <HelpCircle size={12} />}
            {isEligible
              ? isTe ? "అర్హులు (Eligible)" : "Eligible"
              : isTe ? "అర్హత ఉండవచ్చు (May be eligible)" : "May be eligible"}
          </span>
        </div>

        <p className="rounded-lg bg-saffron/10 px-2.5 py-1.5 text-xs font-medium text-ink dark:text-saffron">
          <b>{isTe ? "ఎందుకు సరిపోతుంది: " : "Why this matches you: "}</b>
          {reason}
        </p>

        <p className="line-clamp-3 break-words text-sm text-slate-600 dark:text-slate-300">
          {pickLocalized(s, "summary")}
        </p>
        {pickLocalized(s, "benefit") && (
          <p className="line-clamp-2 break-words rounded-lg bg-india-green/5 p-2 text-sm dark:bg-white/5">
            <b>{t("benefit")}:</b> {pickLocalized(s, "benefit")}
          </p>
        )}
        <p className="flex items-center gap-1 text-xs opacity-60">
          <FileText size={12} /> {s.documents.length} {t("docsNeeded")}
        </p>
        <div className="mt-auto flex flex-wrap gap-2">
          <Link to={`/apply?scheme=${encodeURIComponent(s.id)}`} className="btn-ghost text-sm">
            {t("details")}
          </Link>
          <a
            className="btn-primary text-sm"
            href={action.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            {isTe ? action.labelTe : action.labelEn} <ExternalLink size={14} />
          </a>
          <button
            type="button"
            onClick={() => toggleSavedScheme(s)}
            className={`btn-ghost text-sm ${isSaved ? "!border-saffron bg-saffron/10 text-ink dark:text-saffron" : ""}`}
            aria-pressed={isSaved}
          >
            {isSaved ? <BookmarkCheck size={14} /> : <Bookmark size={14} />}
            {isSaved ? (isTe ? "సేవ్ అయింది" : "Saved") : (isTe ? "సేవ్ చేయండి" : "Save")}
          </button>
        </div>
      </TiltCard>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">
            {profileActive ? (isTe ? "మీకు సరిపోయే పథకాలు" : "Eligible Schemes") : t("schemes")}
          </h1>
          {profileActive && (
            <p className="text-xs opacity-70">
              {isTe
                ? `మీ ప్రొఫైల్ ఆధారంగా కేంద్ర మరియు ${profile.state ?? "మీ రాష్ట్ర"} పథకాలు మాత్రమే చూపబడుతున్నాయి.`
                : `Filtered using your profile rules (Central${profile.state ? ` + ${profile.state}` : ""}). Updates automatically when your profile changes.`}
            </p>
          )}
        </div>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          {visibleItems.length} {isTe ? "ఈ పేజీలో" : "on this page"} · {total.toLocaleString()} {t("matchingCountLabel")}
        </p>
      </div>

      {profileActive && (
        <div className="glass flex flex-wrap items-center justify-between gap-3 border-saffron/35 bg-saffron/5 px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-bold text-ink dark:text-white">
              {showAll
                ? isTe ? "అన్ని పథకాలు చూపుతోంది" : "Showing all schemes"
                : isTe ? "మీ ప్రొఫైల్‌కు సరిపోయే పథకాలు:" : "Matched to your profile:"}
            </span>
            {!showAll && occFilter && (
              <span className="rounded-full bg-saffron/20 px-2.5 py-0.5 font-bold text-ink dark:text-saffron">
                {isTe ? occFilter.labelTe : occFilter.labelEn}
              </span>
            )}
            {!showAll && profile.state && (
              <span className="rounded-full bg-india-green/15 px-2.5 py-0.5 font-bold text-india-green dark:text-emerald-300">
                Central + {profile.state}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn-ghost !px-2.5 !py-1 text-xs"
              onClick={() => {
                setShowAll((v) => !v);
                setPage(1);
              }}
            >
              {showAll
                ? isTe ? "నా ప్రొఫైల్ పథకాలు చూపండి" : "Match my profile"
                : isTe ? "అన్ని పథకాలు చూపండి" : "Show all schemes"}
            </button>
            <Link to="/profile" className="font-semibold text-saffron underline">
              {isTe ? "ప్రొఫైల్ మార్చండి" : "Edit profile"}
            </Link>
          </div>
        </div>
      )}

      {!profileActive && (
        <div className="glass flex flex-wrap items-center justify-between gap-3 border-saffron/40 bg-saffron/10 p-4 text-sm">
          <span>
            {isTe
              ? "మీకు సరిపోయే పథకాలను చూడటానికి దయచేసి నా ప్రొఫైల్‌ను పూర్తి చేయండి."
              : "Complete My Profile to filter down to schemes you are Eligible or May be eligible for."}
          </span>
          <Link to="/profile" className="btn-primary !py-1.5 text-xs">
            {t("profile")}
          </Link>
        </div>
      )}

      <div className="relative">
        <Search size={16} className="pointer-events-none absolute top-3.5 start-3 opacity-50" />
        <input
          className="field ps-9"
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder={t("searchSchemes")}
          aria-label={t("searchSchemes")}
        />
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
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
      </div>

      {state === "loading" && !items.length ? (
        <LoadState state="loading" retry={load} />
      ) : !visibleItems.length ? (
        <p className="glass p-8 text-center opacity-70">{t("empty")}</p>
      ) : (
        <div className="space-y-8">
          {eligibleSchemes.length > 0 && (
            <section className="space-y-3">
              <h2 className="flex items-center gap-2 text-lg font-bold text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 size={20} />
                {isTe ? `అర్హులు (${eligibleSchemes.length})` : `Eligible (${eligibleSchemes.length})`}
              </h2>
              <motion.div
                key={`el-${page}-${search}-${JSON.stringify(filter)}`}
                variants={stagger}
                initial="hidden"
                animate="show"
                className="grid gap-4 md:grid-cols-2 lg:grid-cols-3"
              >
                {eligibleSchemes.map((s) => renderCard(s, true))}
              </motion.div>
            </section>
          )}

          {maybeSchemes.length > 0 && (
            <section className="space-y-3">
              <h2 className="flex items-center gap-2 text-lg font-bold text-amber-700 dark:text-amber-300">
                <HelpCircle size={20} />
                {isTe ? `అర్హత ఉండవచ్చు (${maybeSchemes.length})` : `May be eligible (${maybeSchemes.length})`}
              </h2>
              <motion.div
                key={`mb-${page}-${search}-${JSON.stringify(filter)}`}
                variants={stagger}
                initial="hidden"
                animate="show"
                className="grid gap-4 md:grid-cols-2 lg:grid-cols-3"
              >
                {maybeSchemes.map((s) => renderCard(s, false))}
              </motion.div>
            </section>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        <button
          className="btn-ghost text-sm"
          disabled={page <= 1}
          onClick={() => {
            setPage((p) => Math.max(1, p - 1));
            window.scrollTo(0, 0);
          }}
        >
          {t("previous")}
        </button>
        <span className="text-sm text-slate-600 dark:text-slate-300">
          {t("pageLabel")} {page} {t("ofLabel")} {totalPages} ({total.toLocaleString()} {t("totalLabel")})
        </span>
        <button
          className="btn-ghost text-sm"
          disabled={page >= totalPages}
          onClick={() => {
            setPage((p) => Math.min(totalPages, p + 1));
            window.scrollTo(0, 0);
          }}
        >
          {t("nextPage")}
        </button>
      </div>
    </div>
  );
}
