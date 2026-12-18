import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronDown, Minus, X } from "lucide-react";
import { useState } from "react";
import { useApp } from "../contexts/AppContext";
import type { AgentStatus, ServerEvent } from "../types";

const agents = ["orchestrator", "scheme_finder", "eligibility", "documents", "guide"] as const;
const ring: Record<AgentStatus, string> = {
  idle: "border-slate-300 dark:border-white/15",
  running: "border-saffron shadow-[0_0_22px] shadow-saffron/60",
  completed: "border-emerald-brand",
  skipped: "border-dashed border-slate-400 opacity-50",
  failed: "border-rose-500",
};

/** Draws the real backend run: every state here comes from a server event. */
export default function AgentGraph({ events }: { events: ServerEvent[] }) {
  const { t } = useApp();
  const [open, setOpen] = useState(true);
  const status: Record<string, AgentStatus> = {};
  events.forEach((e) => { if (e.agent && e.status) status[e.agent] = e.status; });

  return (
    <section className="glass p-4">
      <button className="flex w-full items-center justify-between font-bold" onClick={() => setOpen(!open)} aria-expanded={open}>
        {t("activity")}
        <ChevronDown className={`transition ${open ? "rotate-180" : ""}`} size={18} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0 }} animate={{ height: "auto" }} exit={{ height: 0 }} className="overflow-hidden">
            <ol className="pt-4">
              {agents.map((name, i) => {
                const state = status[name] ?? "idle";
                const last = [...events].reverse().find((e) => e.agent === name);
                return (
                  <li key={name}>
                    {i > 0 && (
                      <svg width="44" height="22" aria-hidden="true">
                        <line x1="22" y1="0" x2="22" y2="22" strokeWidth="2"
                          className={state === "running" ? "flow stroke-saffron" : state === "completed" ? "stroke-emerald-brand" : "stroke-slate-400/40"} />
                      </svg>
                    )}
                    <div className="flex items-center gap-3">
                      <motion.span animate={{ scale: state === "running" ? [1, 1.12, 1] : 1 }}
                        transition={{ repeat: state === "running" ? Infinity : 0, duration: 1 }}
                        className={`grid h-11 w-11 shrink-0 place-items-center rounded-full border-2 text-sm font-bold ${ring[state]}`}>
                        {state === "completed" ? <Check size={18} className="text-emerald-brand" />
                          : state === "skipped" ? <Minus size={18} />
                          : state === "failed" ? <X size={18} className="text-rose-500" /> : i + 1}
                      </motion.span>
                      <div className="min-w-0">
                        <p className="text-sm font-semibold">{t(name === "guide" ? "guideAgent" : name)}</p>
                        <p className="truncate text-xs opacity-60" aria-live="polite">{last?.message ?? "—"}</p>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ol>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}
