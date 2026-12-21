import { AlertTriangle, Check, HelpCircle, Save, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import type { Eligibility, Profile, ProfileUpdatePayload, Scheme } from "../types";
import {
  analyzeEligibility,
  type EligibilityOutcome,
  type MissingQuestion,
} from "../utils/eligibilityHelpers";

const OUTCOME_STYLE: Record<EligibilityOutcome, string> = {
  likely_eligible: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  not_eligible: "bg-rose-500/15 text-rose-700 dark:text-rose-300",
  need_more_info: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
};

function outcomeLabel(outcome: EligibilityOutcome, isTe: boolean): string {
  if (outcome === "likely_eligible") return isTe ? "అర్హత ఉండే అవకాశం ఉంది" : "Likely eligible";
  if (outcome === "not_eligible") return isTe ? "అర్హులు కాదు" : "Not eligible";
  return isTe ? "మరింత సమాచారం అవసరం" : "Need more information";
}

export default function EligibilityPanel({
  scheme,
  result,
  onProfileSaved,
}: {
  scheme: Scheme;
  result: Eligibility | null;
  onProfileSaved?: () => void;
}) {
  const { lang, profile, setProfile, pick } = useApp();
  const { user, updateUserProfile } = useAuth();
  const isTe = lang === "te";

  const analysis = analyzeEligibility(scheme, profile, result);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [savedOk, setSavedOk] = useState(false);

  // Reset draft answers when the scheme or missing fields change
  useEffect(() => {
    setAnswers({});
    setSaveError("");
    setSavedOk(false);
  }, [scheme.id, analysis.missingProfileFields.map((f) => f.key).join(",")]);

  async function handleSaveMissing(e: FormEvent) {
    e.preventDefault();
    setSaveError("");
    setSavedOk(false);

    const nextProfile: Profile = { ...profile };
    const apiPayload: ProfileUpdatePayload = {};
    let hasChanges = false;

    for (const q of analysis.missingProfileFields) {
      const raw = (answers[q.key] ?? "").trim();
      if (!raw) continue;
      hasChanges = true;
      if (q.key === "age") {
        const n = Number(raw);
        if (!Number.isInteger(n) || n < 1 || n > 120) {
          setSaveError(isTe ? "దయచేసి 1 నుండి 120 మధ్య వయస్సును నమోదు చేయండి." : "Please enter an age between 1 and 120.");
          return;
        }
        nextProfile.age = n;
        apiPayload.age = n;
      } else if (q.key === "annual_income") {
        const n = Number(raw);
        if (Number.isNaN(n) || n < 0) {
          setSaveError(isTe ? "దయచేసి సరైన ఆదాయాన్ని నమోదు చేయండి." : "Please enter a valid non-negative income.");
          return;
        }
        nextProfile.annual_income = n;
        apiPayload.annual_income_range = String(Math.round(n));
      } else if (q.key === "state") {
        nextProfile.state = raw;
        apiPayload.state = raw;
      } else if (q.key === "district") {
        nextProfile.district = raw;
        apiPayload.district = raw;
      } else if (q.key === "occupation") {
        nextProfile.occupation = raw;
        apiPayload.occupation_category = raw;
      } else if (q.key === "gender") {
        nextProfile.gender = raw;
        apiPayload.gender = raw;
      } else if (q.key === "education") {
        nextProfile.education = raw;
      } else if (q.key === "category") {
        nextProfile.category = raw;
      }
    }

    if (!hasChanges) {
      setSaveError(isTe ? "దయచేసి కనీసం ఒక సమాధానం నమోదు చేయండి." : "Please fill at least one answer.");
      return;
    }

    setSaving(true);
    try {
      setProfile(nextProfile);
      // Persist to backend My Profile when signed in (only backend-supported fields)
      if (user && Object.keys(apiPayload).length > 0) {
        await updateUserProfile(apiPayload);
        // Keep fields not yet stored on backend (education, category) intact in local profile state
        setProfile(nextProfile);
      }
      setSavedOk(true);
      setAnswers({});
      onProfileSaved?.();
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : isTe ? "సేవ్ చేయలేకపోయాము." : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* Outcome Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-bold">
          {isTe ? "అర్హత తనిఖీ ఫలితం" : "Eligibility check"}
        </h3>
        <span className={`rounded-full px-3 py-1 text-xs font-bold ${OUTCOME_STYLE[analysis.outcome]}`}>
          {outcomeLabel(analysis.outcome, isTe)}
        </span>
      </div>

      {/* Mandatory Disclaimer */}
      <p className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-400/30 dark:bg-amber-400/15 dark:text-amber-100">
        <AlertTriangle size={15} className="mt-0.5 shrink-0" />
        <span>
          {isTe
            ? "మీ సమాధానాల ఆధారంగా. తుది అర్హతను సంబంధిత శాఖ ధృవీకరిస్తుంది."
            : "Based on your answers. Final eligibility is verified by the department."}
        </span>
      </p>

      {/* Highlighted failed rules when Not eligible */}
      {analysis.failedRules.length > 0 && (
        <div className="rounded-xl border border-rose-300 bg-rose-50/80 p-3 text-sm dark:border-rose-500/40 dark:bg-rose-500/15">
          <p className="mb-1.5 text-xs font-bold uppercase tracking-wide text-rose-700 dark:text-rose-300">
            {isTe ? "సరిపోలని నియమం(లు):" : "Failed rule(s):"}
          </p>
          <ul className="space-y-1">
            {analysis.failedRules.map((c) => (
              <li key={c.id} className="flex items-start gap-2 text-rose-800 dark:text-rose-200">
                <X size={16} className="mt-0.5 shrink-0" />
                <span>{pick({ label: c.labelEn, label_te: c.labelTe }, "label")}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Rule-by-rule breakdown */}
      {analysis.comparisons.length > 0 ? (
        <ul className="space-y-2 text-sm">
          {analysis.comparisons.map((c) => (
            <li
              key={c.id}
              className="flex gap-2 rounded-xl border border-slate-200 p-3 dark:border-white/10"
            >
              {c.outcome === "match" ? (
                <Check size={18} className="mt-0.5 shrink-0 text-emerald-brand" />
              ) : c.outcome === "mismatch" ? (
                <X size={18} className="mt-0.5 shrink-0 text-rose-500" />
              ) : (
                <HelpCircle size={18} className="mt-0.5 shrink-0 text-amber-500" />
              )}
              <div>
                <p className="font-semibold">
                  {pick({ label: c.labelEn, label_te: c.labelTe }, "label")}
                </p>
                <p className="text-xs opacity-70">
                  {pick({ detail: c.detailEn, detail_te: c.detailTe }, "detail")}
                </p>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl bg-slate-200/60 p-3 text-sm dark:bg-white/5">
          {isTe
            ? "ఈ పథకానికి స్పష్టమైన అర్హత నియమాలు ఇంకా ధృవీకరించబడలేదు. మేము ఊహించము — దయచేసి అధికారిక పోర్టల్‌లో తనిఖీ చేయండి."
            : "This scheme's data does not clearly state structured eligibility rules yet. We won't guess — showing Need more information."}
        </p>
      )}

      {/* Inline questions for missing rule-referenced profile details ONLY (max 5, never Aadhaar) */}
      {analysis.missingProfileFields.length > 0 && (
        <form
          onSubmit={handleSaveMissing}
          className="space-y-3 rounded-xl border border-saffron/40 bg-saffron/5 p-4"
        >
          <div>
            <h4 className="text-sm font-bold text-ink dark:text-white">
              {isTe
                ? "అర్హతను తనిఖీ చేయడానికి కొన్ని వివరాలు అవసరం"
                : "Answer a few missing details to check eligibility"}
            </h4>
            <p className="text-xs opacity-70">
              {isTe
                ? "పత్రాల అప్‌లోడ్ లేదా ఆధార్ అవసరం లేదు. మీ సమాధానాలు నా ప్రొఫైల్‌లో సేవ్ అవుతాయి."
                : "No document uploads or Aadhaar needed. New answers are saved to My Profile."}
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {analysis.missingProfileFields.map((q: MissingQuestion) => (
              <label key={q.key} className="block">
                <span className="mb-1 block text-xs font-semibold">
                  {isTe ? q.labelTe : q.labelEn}
                </span>
                {q.type === "select" ? (
                  <select
                    className="field !py-2 text-sm"
                    value={answers[q.key] ?? ""}
                    onChange={(e) => setAnswers((prev) => ({ ...prev, [q.key]: e.target.value }))}
                  >
                    <option value="">{isTe ? "ఎంచుకోండి" : "Select"}</option>
                    {q.options?.map((o) => (
                      <option key={o.value} value={o.value}>
                        {isTe ? o.te : o.en}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="field !py-2 text-sm"
                    type={q.type}
                    min={q.type === "number" ? 0 : undefined}
                    value={answers[q.key] ?? ""}
                    onChange={(e) => setAnswers((prev) => ({ ...prev, [q.key]: e.target.value }))}
                  />
                )}
              </label>
            ))}
          </div>

          {saveError && (
            <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">
              {saveError}
            </p>
          )}
          {savedOk && (
            <p role="status" className="text-xs text-emerald-700 dark:text-emerald-300">
              {isTe ? "ప్రొఫైల్‌లో సేవ్ అయింది!" : "Saved to My Profile!"}
            </p>
          )}

          <button type="submit" disabled={saving} className="btn-primary !py-2 text-sm">
            <Save size={14} />
            {saving
              ? isTe
                ? "సేవ్ అవుతోంది…"
                : "Saving…"
              : isTe
                ? "ప్రొఫైల్‌లో సేవ్ చేసి మళ్లీ తనిఖీ చేయండి"
                : "Save to profile & re-check"}
          </button>
        </form>
      )}
    </div>
  );
}
