import { AnimatePresence, motion } from "framer-motion";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import type { Key } from "../i18n";
import type { Profile } from "../types";

// [value, English, Telugu]
type Option = [string, string, string];
const STATES_28: Option[] = [
  ["Andhra Pradesh", "Andhra Pradesh", "ఆంధ్రప్రదేశ్"],
  ["Arunachal Pradesh", "Arunachal Pradesh", "అరుణాచల్ ప్రదేశ్"],
  ["Assam", "Assam", "అస్సాం"],
  ["Bihar", "Bihar", "బీహార్"],
  ["Chhattisgarh", "Chhattisgarh", "ఛత్తీస్‌గఢ్"],
  ["Goa", "Goa", "గోవా"],
  ["Gujarat", "Gujarat", "గుజరాత్"],
  ["Haryana", "Haryana", "హర్యానా"],
  ["Himachal Pradesh", "Himachal Pradesh", "హిమాచల్ ప్రదేశ్"],
  ["Jharkhand", "Jharkhand", "జార్ఖండ్"],
  ["Karnataka", "Karnataka", "కర్ణాటక"],
  ["Kerala", "Kerala", "కేరళ"],
  ["Madhya Pradesh", "Madhya Pradesh", "మధ్యప్రదేశ్"],
  ["Maharashtra", "Maharashtra", "మహారాష్ట్ర"],
  ["Manipur", "Manipur", "మణిపూర్"],
  ["Meghalaya", "Meghalaya", "మేఘాలయ"],
  ["Mizoram", "Mizoram", "మిజోరం"],
  ["Nagaland", "Nagaland", "నాగాలాండ్"],
  ["Odisha", "Odisha", "ఒడిశా"],
  ["Punjab", "Punjab", "పంజాబ్"],
  ["Rajasthan", "Rajasthan", "రాజస్థాన్"],
  ["Sikkim", "Sikkim", "సిక్కిం"],
  ["Tamil Nadu", "Tamil Nadu", "తమిళనాడు"],
  ["Telangana", "Telangana", "తెలంగాణ"],
  ["Tripura", "Tripura", "త్రిపుర"],
  ["Uttar Pradesh", "Uttar Pradesh", "ఉత్తర ప్రదేశ్"],
  ["Uttarakhand", "Uttarakhand", "ఉత్తరాఖండ్"],
  ["West Bengal", "West Bengal", "పశ్చిమ బెంగాల్"],
];
const UTS_8: Option[] = [
  ["Andaman and Nicobar Islands", "Andaman and Nicobar Islands", "అండమాన్ మరియు నికోబార్ దీవులు"],
  ["Chandigarh", "Chandigarh", "చండీగఢ్"],
  ["Dadra & Nagar Haveli and Daman & Diu", "Dadra & Nagar Haveli and Daman & Diu", "దాద్రా & నగర్ హవేలీ మరియు దమన్ & దియు"],
  ["Delhi", "Delhi", "ఢిల్లీ"],
  ["Jammu and Kashmir", "Jammu and Kashmir", "జమ్మూ మరియు కాశ్మీర్"],
  ["Ladakh", "Ladakh", "లడఖ్"],
  ["Lakshadweep", "Lakshadweep", "లక్షద్వీప్"],
  ["Puducherry", "Puducherry", "పుదుచ్చేరి"],
];
const options: Record<string, Option[]> = {
  state: [...STATES_28, ...UTS_8],
  occupation: [["student", "Student", "విద్యార్థి"], ["farmer", "Farmer", "రైతు"],
    ["self_employed", "Self-employed", "స్వయం ఉపాధి"], ["employee", "Employee", "ఉద్యోగి"],
    ["unemployed", "Unemployed", "నిరుద్యోగి"], ["retired", "Retired", "పదవీ విరమణ"]],
  education: [["school", "School", "పాఠశాల"], ["intermediate", "Intermediate", "ఇంటర్మీడియట్"],
    ["degree", "Degree", "డిగ్రీ"], ["postgraduate", "Postgraduate", "పోస్ట్ గ్రాడ్యుయేట్"]],
  category: [["general", "General", "జనరల్"], ["obc", "BC / OBC", "బీసీ"], ["sc", "SC", "ఎస్సీ"], ["st", "ST", "ఎస్టీ"]],
  gender: [["female", "Female", "స్త్రీ"], ["male", "Male", "పురుషుడు"], ["other", "Other", "ఇతర"]],
  needs: [["education", "Education", "విద్య"], ["agriculture", "Farming", "వ్యవసాయం"],
    ["health", "Health", "ఆరోగ్యం"], ["pension", "Pension", "పెన్షన్"], ["business", "Business", "వ్యాపారం"]],
};

export default function ProfilePage() {
  const { t, pick, profile, setProfile, consent, setConsent } = useApp();
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Profile>(profile);
  const [error, setError] = useState<keyof Profile | null>(null);
  const label = ([, en, te]: Option) => pick({ label: en, label_te: te }, "label");
  const set = (key: keyof Profile, value: unknown) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setError(null);
  };

  const next = () => {
    const required: (keyof Profile)[][] = [["age", "state"], ["occupation", "annual_income"], []];
    const bad = required[step].find((key) => {
      const value = draft[key];
      if (value === null || value === "") return true;
      if (key === "age") return Number(value) < 1 || Number(value) > 120 || !Number.isInteger(value);
      return key === "annual_income" && (Number(value) < 0 || Number(value) > 1e9 || !Number.isInteger(value));
    });
    if (bad) return setError(bad);
    setStep(step + 1);
  };

  const number = (key: "age" | "annual_income", title: Key) => (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{t(title)}</span>
      <input className="field" type="number" min={0} inputMode="numeric" value={draft[key] ?? ""}
        aria-invalid={error === key} onChange={(e) => set(key, e.target.value === "" ? null : Number(e.target.value))} />
      {error === key && <span role="alert" className="text-sm text-rose-500">{t("required")}</span>}
    </label>
  );
  const select = (key: "state" | "occupation" | "education" | "category" | "gender", title: Key) => (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{t(title)}</span>
      <select className="field" value={draft[key] ?? ""} aria-invalid={error === key}
        onChange={(e) => set(key, e.target.value || null)}>
        <option value="">{t("select")}</option>
        {key === "state" ? (
          <>
            <optgroup label="States (28)">
              {STATES_28.map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)}
            </optgroup>
            <optgroup label="Union Territories (8)">
              {UTS_8.map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)}
            </optgroup>
          </>
        ) : (
          options[key].map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)
        )}
      </select>
      {error === key && <span role="alert" className="text-sm text-rose-500">{t("required")}</span>}
    </label>
  );

  const review: [Key, string | number | null][] = [
    ["age", draft.age], ["state", draft.state], ["district", draft.district],
    ["occupation", draft.occupation], ["income", draft.annual_income], ["education", draft.education],
    ["category", draft.category], ["gender", draft.gender], ["needs", draft.needs.join(", ")],
  ];

  return (
    <form className="glass mx-auto max-w-xl p-6" noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (step < 3) return next();
        setProfile(draft);
        navigate("/schemes");
      }}>
      <div className="mb-6 h-2 overflow-hidden rounded-full bg-slate-300 dark:bg-white/10"
        role="progressbar" aria-valuenow={step + 1} aria-valuemin={1} aria-valuemax={4}>
        <motion.div className="h-full bg-gradient-to-r from-saffron to-emerald-brand" animate={{ width: `${(step + 1) * 25}%` }} />
      </div>
      <AnimatePresence mode="wait">
        <motion.div key={step} initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -30 }} className="space-y-4">
          {step === 0 && <>
            {number("age", "age")}
            {select("state", "state")}
            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("district")}</span>
              <input className="field" maxLength={60} value={draft.district ?? ""} onChange={(e) => set("district", e.target.value || null)} />
            </label>
          </>}
          {step === 1 && <>
            {select("occupation", "occupation")}
            {number("annual_income", "income")}
            {select("education", "education")}
          </>}
          {step === 2 && <>
            {select("gender", "gender")}
            {select("category", "category")}
            <fieldset>
              <legend className="mb-2 text-sm font-medium">{t("needs")}</legend>
              <div className="flex flex-wrap gap-2">
                {options.needs.map((o) => {
                  const on = draft.needs.includes(o[0]);
                  return (
                    <button type="button" key={o[0]} aria-pressed={on} className={on ? "btn-primary" : "btn-ghost"}
                      onClick={() => set("needs", on ? draft.needs.filter((n) => n !== o[0]) : [...draft.needs, o[0]])}>
                      {label(o)}
                    </button>
                  );
                })}
              </div>
            </fieldset>
          </>}
          {step === 3 && <>
            <h2 className="text-xl font-bold">{t("review")}</h2>
            <dl className="divide-y divide-slate-200 text-sm dark:divide-white/10">
              {review.map(([key, value]) => (
                <div key={key} className="flex justify-between gap-4 py-2">
                  <dt className="opacity-60">{t(key)}</dt><dd className="font-semibold">{value || value === 0 ? value : "—"}</dd>
                </div>
              ))}
            </dl>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              {t("consent")}
            </label>
          </>}
        </motion.div>
      </AnimatePresence>
      <div className="mt-6 flex justify-between gap-3">
        <button type="button" className="btn-ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>{t("back")}</button>
        <button type="submit" className="btn-primary">{t(step === 3 ? "save" : "next")}</button>
      </div>
    </form>
  );
}
