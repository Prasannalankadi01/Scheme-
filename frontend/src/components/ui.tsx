import { animate, motion, useMotionValue, useReducedMotion, useSpring } from "framer-motion";
import { useCallback, useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { Eligibility, Scheme, Status } from "../types";
import { resolveSchemeSearchQuery } from "../utils/schemeSearch";

export const stagger = { show: { transition: { staggerChildren: 0.08 } } };
export const rise = { hidden: { opacity: 0, y: 18 }, show: { opacity: 1, y: 0 } };

/** Card that tilts toward a mouse pointer. Touch and reduced-motion users get a flat card. */
export function TiltCard({ children, className = "" }: { children: ReactNode; className?: string }) {
  const reduce = useReducedMotion();
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const rotateX = useSpring(x, { stiffness: 200, damping: 20 });
  const rotateY = useSpring(y, { stiffness: 200, damping: 20 });
  const move = (event: PointerEvent<HTMLDivElement>) => {
    if (reduce || event.pointerType !== "mouse") return;
    const box = event.currentTarget.getBoundingClientRect();
    x.set(-((event.clientY - box.top) / box.height - 0.5) * 8);
    y.set(((event.clientX - box.left) / box.width - 0.5) * 8);
  };
  return (
    <motion.div
      variants={rise}
      onPointerMove={move}
      onPointerLeave={() => { x.set(0); y.set(0); }}
      style={{ rotateX, rotateY, transformPerspective: 900 }}
      className={`glass p-5 ${className}`}
    >
      {children}
    </motion.div>
  );
}

export function Counter({ to }: { to: number }) {
  const reduce = useReducedMotion();
  const [value, setValue] = useState(0);
  useEffect(() => {
    if (reduce) return setValue(to);
    const controls = animate(0, to, { duration: 1.4, onUpdate: (v) => setValue(Math.round(v)) });
    return () => controls.stop();
  }, [to, reduce]);
  return <>{value}</>;
}

export function Ring({ percent, size = 64, label }: { percent: number; size?: number; label: string }) {
  const colour = percent === 100 ? "#10a37f" : "#ff9933";
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg viewBox="0 0 40 40" className="-rotate-90">
        <circle cx="20" cy="20" r="17" fill="none" strokeWidth="4" className="stroke-slate-300 dark:stroke-white/15" />
        <motion.circle cx="20" cy="20" r="17" fill="none" stroke={colour} strokeWidth="4" strokeLinecap="round"
          initial={{ pathLength: 0 }} animate={{ pathLength: percent / 100 }} transition={{ duration: 0.9 }} />
      </svg>
      <span className="absolute inset-0 grid place-items-center text-xs font-bold">{percent}%</span>
    </div>
  );
}

const badgeColours: Record<Status, string> = {
  eligible: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  not_eligible: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
  needs_verification: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
};

export function Badge({ status }: { status: Status }) {
  const { t } = useApp();
  return <span className={`rounded-full px-3 py-1 text-xs font-bold ${badgeColours[status]}`}>{t(status)}</span>;
}

/** Loads a single selected scheme + searchable picker options without loading thousands at once. */
export function useSchemeSelection(requestedId: string | null, requireExplicitSelection = false) {
  const { lang, profile } = useApp();
  const [scheme, setScheme] = useState<Scheme | null>(null);
  const [result, setResult] = useState<Eligibility | null>(null);
  const [options, setOptions] = useState<Scheme[]>([]);
  const [query, setQuery] = useState("");
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const activeRequest = ++requestId.current;
    setState("loading");
    try {
      const searchQuery = await resolveSchemeSearchQuery(query, lang);
      if (activeRequest !== requestId.current) return;
      const browse = await api.browseSchemes({
        q: searchQuery,
        q_native: lang === "en" ? undefined : query,
        lang,
        page: 1,
        page_size: 20,
      });
      if (activeRequest !== requestId.current) return;
      setOptions(browse.items);
      const targetId = requireExplicitSelection ? requestedId : requestedId || browse.items[0]?.id;
      if (!targetId) {
        setScheme(null);
        setResult(null);
        setState("ready");
        return;
      }
      const [detail, checks] = await Promise.all([
        api.scheme(targetId, lang),
        api.eligibility(profile, [targetId]),
      ]);
      if (activeRequest !== requestId.current) return;
      setScheme(detail);
      setResult(checks[0] ?? null);
      setState("ready");
    } catch {
      if (activeRequest === requestId.current) setState("error");
    }
  }, [lang, requestedId, query, profile]);

  useEffect(() => {
    const timer = setTimeout(load, query ? 200 : 0);
    return () => {
      clearTimeout(timer);
      requestId.current += 1;
    };
  }, [load, query]);

  return { scheme, result, options, query, setQuery, state, reload: load };
}

export function SchemePicker({
  scheme,
  options,
  query,
  onQuery,
  onSelect,
}: {
  scheme: Scheme;
  options: Scheme[];
  query: string;
  onQuery: (q: string) => void;
  onSelect: (id: string) => void;
}) {
  const { t, pickLocalized } = useApp();
  const merged = options.some((o) => o.id === scheme.id) ? options : [scheme, ...options];
  return (
    <div className="mb-4 space-y-2">
      <input
        className="field"
        type="search"
        value={query}
        onChange={(e) => onQuery(e.target.value)}
        placeholder={t("searchSchemes")}
        aria-label={t("searchSchemes")}
      />
      <label className="block text-sm font-medium">
        {t("chooseScheme")}
        <select className="field mt-1" value={scheme.id} onChange={(e) => onSelect(e.target.value)}>
          {merged.map((s) => (
            <option key={s.id} value={s.id}>
              {pickLocalized(s, "name")} ({s.level} · {s.state})
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function LoadState({ state, retry }: { state: "loading" | "ready" | "error"; retry: () => void }) {
  const { t } = useApp();
  if (state === "loading")
    return (
      <div className="grid gap-4 md:grid-cols-3" aria-busy="true">
        {[0, 1, 2].map((i) => <div key={i} className="skeleton h-52" />)}
      </div>
    );
  if (state === "error")
    return (
      <div className="glass p-6 text-center" role="alert">
        <p className="mb-3">{t("retry")}</p>
        <button className="btn-primary" onClick={retry}>↻</button>
      </div>
    );
  return null;
}

export function Confetti() {
  const reduce = useReducedMotion();
  if (reduce) return null;
  const colours = ["#ff9933", "#10a37f", "#ffffff", "#3b5bdb"];
  return (
    <div className="pointer-events-none fixed inset-0 z-50 overflow-hidden" aria-hidden="true">
      {Array.from({ length: 60 }, (_, i) => (
        <motion.span key={i} className="absolute top-0 h-3 w-2"
          style={{ left: `${(i * 37) % 100}%`, background: colours[i % colours.length] }}
          initial={{ y: -20, opacity: 1, rotate: 0 }}
          animate={{ y: "105vh", opacity: 0, rotate: (i % 2 ? 1 : -1) * 540, x: ((i % 7) - 3) * 30 }}
          transition={{ duration: 2 + (i % 5) * 0.25, delay: (i % 10) * 0.05 }} />
      ))}
    </div>
  );
}
