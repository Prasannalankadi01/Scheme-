import { motion } from "framer-motion";
import {
  ArrowRight,
  Bot,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  GraduationCap,
  HeartPulse,
  Sprout,
  UserRound,
  Users,
  Wallet,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Counter, TiltCard, rise, stagger } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";

const categories = [
  { icon: Sprout, q: "farmer", key: "catFarmers" as const },
  { icon: GraduationCap, q: "student", key: "catStudents" as const },
  { icon: Users, q: "women", key: "catWomen" as const },
  { icon: HeartPulse, q: "health", key: "catHealth" as const },
  { icon: Building2, q: "housing", key: "catHousing" as const },
  { icon: Wallet, q: "pension", key: "catPension" as const },
];

const trust = ["trustLangs", "trustChecklist", "trustGuide"] as const;

export default function Landing() {
  const { t, lang } = useApp();
  const [schemeCount, setSchemeCount] = useState(0);
  useEffect(() => {
    api.health().then((h) => setSchemeCount(h.schemes || 0)).catch(() => { });
  }, []);
  const steps = [
    { icon: UserRound, title: t("step1"), text: t("step1d") },
    { icon: Bot, title: t("step2"), text: t("step2d") },
    { icon: ClipboardCheck, title: t("step3"), text: t("step3d") },
  ];

  return (
    <>
      <section className="relative isolate py-12 text-center sm:py-20">
        <div className="aurora"><span /><span /><span /></div>
        <motion.h1 key={lang} variants={stagger} initial="hidden" animate="show"
          className="mx-auto max-w-4xl text-4xl leading-tight font-extrabold sm:text-6xl sm:leading-tight">
          {t("headline").split(" ").map((word, i) => (
            <motion.span key={i} variants={rise} className="mr-[0.25em] inline-block">{word}</motion.span>
          ))}
        </motion.h1>
        <p className="mx-auto mt-5 max-w-2xl text-lg text-slate-600 dark:text-slate-300">{t("sub")}</p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link to="/profile" className="btn-primary">{t("find")} <ArrowRight size={18} /></Link>
          <button className="btn-ghost" onClick={() => document.getElementById("how")?.scrollIntoView({ behavior: "smooth" })}>
            {t("how")}
          </button>
        </div>
        <ul className="mt-8 flex flex-wrap justify-center gap-x-6 gap-y-2 text-sm text-slate-600 dark:text-slate-300">
          {trust.map((key) => (
            <li key={key} className="flex items-center gap-1.5">
              <CheckCircle2 size={16} className="text-india-green dark:text-emerald-brand" /> {t(key)}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="categories-title">
        <h2 id="categories-title" className="mb-1 text-center text-2xl font-bold">
          {t("browseCategory")}
        </h2>
        <p className="mb-6 text-center text-sm text-slate-600 dark:text-slate-300">
          {t("browseCategorySub")}
        </p>
        <motion.div variants={stagger} initial="hidden" whileInView="show" viewport={{ once: true }}
          className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {categories.map(({ icon: Icon, q, key }) => (
            <motion.div key={q} variants={rise}>
              <Link to={`/schemes?q=${encodeURIComponent(q)}`}
                className="glass flex flex-col items-center gap-2 p-4 text-center font-semibold transition hover:-translate-y-1 hover:border-saffron">
                <span className="grid h-12 w-12 place-items-center rounded-full bg-saffron/15 text-saffron">
                  <Icon size={24} />
                </span>
                {t(key)}
              </Link>
            </motion.div>
          ))}
        </motion.div>
      </section>

      <section id="how" className="mt-12 scroll-mt-32">
        <h2 className="mb-6 text-center text-2xl font-bold">{t("howTitle")}</h2>
        <motion.div variants={stagger} initial="hidden" whileInView="show" viewport={{ once: true }} className="grid gap-4 md:grid-cols-3">
          {steps.map(({ icon: Icon, title, text }, i) => (
            <TiltCard key={title}>
              <div className="mb-3 flex items-center gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-full bg-saffron font-bold text-navy">{i + 1}</span>
                <Icon className="text-saffron" size={28} />
              </div>
              <h3 className="font-bold">{title}</h3>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{text}</p>
            </TiltCard>
          ))}
        </motion.div>
      </section>

      <section className="glass mt-10 p-6 text-center">
        <dl className="grid grid-cols-3 gap-4">
          {([[schemeCount, "statSchemes"], [5, "statAgents"], [13, "statLangs"]] as const).map(([value, key]) => (
            <div key={key} className="flex flex-col-reverse">
              <dt className="text-sm text-slate-600 dark:text-slate-300">{t(key)}</dt>
              <dd className="text-4xl font-extrabold text-saffron"><Counter to={value} /></dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs opacity-60">{t("attributionShort")}</p>
      </section>
    </>
  );
}