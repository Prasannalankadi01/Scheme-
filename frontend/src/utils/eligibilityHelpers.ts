import type { Eligibility, Profile, Scheme } from "../types";

export interface ConditionComparison {
  id: string;
  labelEn: string;
  labelTe: string;
  detailEn: string;
  detailTe: string;
  outcome: "match" | "mismatch" | "unknown";
}

export type EligibilityOutcome = "likely_eligible" | "not_eligible" | "need_more_info";

export interface MissingQuestion {
  key: keyof Profile;
  labelEn: string;
  labelTe: string;
  type: "number" | "text" | "select";
  options?: { value: string; en: string; te: string }[];
}

export interface EligibilityAnalysis {
  outcome: EligibilityOutcome;
  comparisons: ConditionComparison[];
  failedRules: ConditionComparison[];
  missingProfileFields: MissingQuestion[];
  allMissingCount: number;
}

const QUESTION_META: Partial<Record<keyof Profile, Omit<MissingQuestion, "key">>> = {
  age: { labelEn: "Age (years)", labelTe: "వయస్సు (సంవత్సరాలు)", type: "number" },
  state: { labelEn: "State / UT", labelTe: "రాష్ట్రం / కేంద్రపాలిత ప్రాంతం", type: "text" },
  district: { labelEn: "District", labelTe: "జిల్లా", type: "text" },
  occupation: { labelEn: "Occupation", labelTe: "వృత్తి", type: "text" },
  annual_income: { labelEn: "Annual family income (Rs)", labelTe: "వార్షిక కుటుంబ ఆదాయం (రూ.)", type: "number" },
  education: { labelEn: "Education level", labelTe: "విద్యా అర్హత", type: "text" },
  category: {
    labelEn: "Social category",
    labelTe: "సామాజిక వర్గం",
    type: "select",
    options: [
      { value: "General", en: "General", te: "జనరల్" },
      { value: "OBC", en: "OBC", te: "OBC" },
      { value: "SC", en: "SC", te: "SC" },
      { value: "ST", en: "ST", te: "ST" },
      { value: "EWS", en: "EWS", te: "EWS" },
    ],
  },
  gender: {
    labelEn: "Gender",
    labelTe: "లింగం",
    type: "select",
    options: [
      { value: "Female", en: "Female", te: "మహిళ" },
      { value: "Male", en: "Male", te: "పురుషుడు" },
      { value: "Other", en: "Other", te: "ఇతర" },
    ],
  },
};

const MAX_QUESTIONS = 5;

function isProfileKey(k: string): k is keyof Profile {
  return k in QUESTION_META;
}

function isMissingValue(value: unknown): boolean {
  return value === null || value === undefined || value === "";
}

export function analyzeEligibility(
  scheme: Scheme,
  profile: Profile,
  eligibility: Eligibility | null,
): EligibilityAnalysis {
  const comparisons: ConditionComparison[] = [];
  const missingMap = new Map<keyof Profile, MissingQuestion>();

  const addMissing = (key: keyof Profile) => {
    const meta = QUESTION_META[key];
    if (!meta) return;
    missingMap.set(key, { key, ...meta });
  };

  if (eligibility?.checks.length) {
    for (const c of eligibility.checks) {
      if (c.passed === null && c.field && isProfileKey(c.field) && isMissingValue(profile[c.field])) {
        addMissing(c.field);
      }
      comparisons.push({
        id: c.rule_id,
        labelEn: c.condition,
        labelTe: c.condition_te || c.condition,
        detailEn: c.passed === true ? "Matches your answers" : c.passed === false ? "Does not match your answers" : "More information needed or rule not clearly stated",
        detailTe: c.passed === true ? "మీ సమాధానాలకు సరిపోతుంది" : c.passed === false ? "మీ సమాధానాలకు సరిపోదు" : "మరింత సమాచారం అవసరం లేదా నియమం స్పష్టంగా లేదు",
        outcome: c.passed === true ? "match" : c.passed === false ? "mismatch" : "unknown",
      });
    }
  }

  const hints = scheme.source_meta?.parsed_eligibility_hints;
  if (hints && !eligibility?.checks.length) {
    // State / UT check
    const targetStates = hints.eligible_states?.filter((s) => s && s.toLowerCase() !== "all") ?? [];
    if (targetStates.length > 0 || (scheme.state && scheme.state !== "All India")) {
      const allowed = targetStates.length ? targetStates : [scheme.state];
      if (!profile.state) {
        addMissing("state");
        comparisons.push({
          id: "hint-state",
          labelEn: `Applicable region: ${allowed.join(", ")}`,
          labelTe: `వర్తించే ప్రాంతం: ${allowed.join(", ")}`,
          detailEn: "State is missing in your profile",
          detailTe: "మీ ప్రొఫైల్‌లో రాష్ట్రం నమోదు చేయలేదు",
          outcome: "unknown",
        });
      } else {
        const ok = allowed.some((s) => s.toLowerCase() === profile.state?.toLowerCase());
        comparisons.push({
          id: "hint-state",
          labelEn: `Applicable region: ${allowed.join(", ")}`,
          labelTe: `వర్తించే ప్రాంతం: ${allowed.join(", ")}`,
          detailEn: ok ? `Matches your state (${profile.state})` : `Your profile lists ${profile.state}`,
          detailTe: ok ? `మీ రాష్ట్రానికి (${profile.state}) సరిపోతుంది` : `మీ ప్రొఫైల్‌లో ${profile.state} ఉంది`,
          outcome: ok ? "match" : "mismatch",
        });
      }
    }

    // Age check
    if (hints.age_min != null || hints.age_max != null) {
      const min = hints.age_min ?? 0;
      const max = hints.age_max ?? 120;
      const rangeEn = hints.age_min != null && hints.age_max != null
        ? `Age ${min} to ${max}`
        : hints.age_min != null ? `Age ${min}+` : `Age up to ${max}`;
      if (profile.age == null) {
        addMissing("age");
        comparisons.push({
          id: "hint-age",
          labelEn: rangeEn,
          labelTe: rangeEn,
          detailEn: "Age is missing in your profile",
          detailTe: "మీ ప్రొఫైల్‌లో వయస్సు లేదు",
          outcome: "unknown",
        });
      } else {
        const ok = profile.age >= min && profile.age <= max;
        comparisons.push({
          id: "hint-age",
          labelEn: rangeEn,
          labelTe: rangeEn,
          detailEn: ok ? `Your age (${profile.age}) is within range` : `Your age (${profile.age}) is outside this range`,
          detailTe: ok ? `మీ వయస్సు (${profile.age}) పరిధిలో ఉంది` : `మీ వయస్సు (${profile.age}) పరిధి వెలుపల ఉంది`,
          outcome: ok ? "match" : "mismatch",
        });
      }
    }

    // Income check
    if (hints.income_max != null) {
      const cap = hints.income_max;
      if (profile.annual_income == null) {
        addMissing("annual_income");
        comparisons.push({
          id: "hint-income",
          labelEn: `Annual income up to Rs ${cap.toLocaleString("en-IN")}`,
          labelTe: `వార్షిక ఆదాయం రూ. ${cap.toLocaleString("en-IN")} లోపు`,
          detailEn: "Annual income is missing in your profile",
          detailTe: "మీ ప్రొఫైల్‌లో వార్షిక ఆదాయం లేదు",
          outcome: "unknown",
        });
      } else {
        const ok = profile.annual_income <= cap;
        comparisons.push({
          id: "hint-income",
          labelEn: `Annual income up to Rs ${cap.toLocaleString("en-IN")}`,
          labelTe: `వార్షిక ఆదాయం రూ. ${cap.toLocaleString("en-IN")} లోపు`,
          detailEn: ok
            ? `Your income (Rs ${profile.annual_income.toLocaleString("en-IN")}) is within limit`
            : `Your income (Rs ${profile.annual_income.toLocaleString("en-IN")}) exceeds limit`,
          detailTe: ok
            ? `మీ ఆదాయం (రూ. ${profile.annual_income.toLocaleString("en-IN")}) పరిమితి లోపు ఉంది`
            : `మీ ఆదాయం (రూ. ${profile.annual_income.toLocaleString("en-IN")}) పరిమితి కంటే ఎక్కువ`,
          outcome: ok ? "match" : "mismatch",
        });
      }
    }

    // Gender check
    if (hints.gender && hints.gender.toLowerCase() !== "all") {
      if (!profile.gender) {
        addMissing("gender");
        comparisons.push({
          id: "hint-gender",
          labelEn: `Gender: ${hints.gender}`,
          labelTe: `లింగం: ${hints.gender}`,
          detailEn: "Gender is missing in your profile",
          detailTe: "మీ ప్రొఫైల్‌లో లింగం లేదు",
          outcome: "unknown",
        });
      } else {
        const ok = profile.gender.toLowerCase() === hints.gender.toLowerCase();
        comparisons.push({
          id: "hint-gender",
          labelEn: `Gender: ${hints.gender}`,
          labelTe: `లింగం: ${hints.gender}`,
          detailEn: ok ? `Matches your gender (${profile.gender})` : `Your profile lists ${profile.gender}`,
          detailTe: ok ? `మీ లింగం (${profile.gender}) సరిపోతుంది` : `మీ ప్రొఫైల్‌లో ${profile.gender} ఉంది`,
          outcome: ok ? "match" : "mismatch",
        });
      }
    }

    // Caste / Category check
    if (hints.caste && hints.caste.length > 0) {
      if (!profile.category) {
        addMissing("category");
        comparisons.push({
          id: "hint-caste",
          labelEn: `Eligible categories: ${hints.caste.join(", ")}`,
          labelTe: `అర్హమైన వర్గాలు: ${hints.caste.join(", ")}`,
          detailEn: "Category is missing in your profile",
          detailTe: "మీ ప్రొఫైల్‌లో వర్గం లేదు",
          outcome: "unknown",
        });
      } else {
        const ok = hints.caste.some((c) => c.toLowerCase() === profile.category?.toLowerCase());
        comparisons.push({
          id: "hint-caste",
          labelEn: `Eligible categories: ${hints.caste.join(", ")}`,
          labelTe: `అర్హమైన వర్గాలు: ${hints.caste.join(", ")}`,
          detailEn: ok ? `Matches your category (${profile.category})` : `Your profile lists ${profile.category}`,
          detailTe: ok ? `మీ వర్గం (${profile.category}) సరిపోతుంది` : `మీ ప్రొఫైల్‌లో ${profile.category} ఉంది`,
          outcome: ok ? "match" : "mismatch",
        });
      }
    }
  }

  const failedRules = comparisons.filter((c) => c.outcome === "mismatch");
  const hasUnknown = comparisons.some((c) => c.outcome === "unknown");
  let outcome: EligibilityOutcome;
  if (failedRules.length > 0) {
    outcome = "not_eligible";
  } else if (!comparisons.length || hasUnknown || scheme.verification_status === "needs_verification") {
    // If rules are missing or unclear, never guess — always show "Need more information".
    outcome = "need_more_info";
  } else {
    outcome = "likely_eligible";
  }

  const allMissing = Array.from(missingMap.values());
  return {
    outcome,
    comparisons,
    failedRules,
    missingProfileFields: allMissing.slice(0, MAX_QUESTIONS),
    allMissingCount: allMissing.length,
  };
}

export interface SchemeExtraField {
  key: string;
  labelEn: string;
  labelTe: string;
  type: "text" | "select" | "number";
  options?: { value: string; en: string; te: string }[];
  required: boolean;
}

export function getSchemeExtraFields(scheme: Scheme): SchemeExtraField[] {
  const fields: SchemeExtraField[] = [];
  const hints = scheme.source_meta?.parsed_eligibility_hints;
  const text = `${scheme.name} ${scheme.summary} ${scheme.source_meta?.eligibility_text ?? ""}`.toLowerCase();

  if (hints?.residence && hints.residence !== "both") {
    fields.push({
      key: "residence_type",
      labelEn: "Residence area",
      labelTe: "నివాస ప్రాంతం",
      type: "select",
      options: [
        { value: "rural", en: "Rural", te: "గ్రామీణ" },
        { value: "urban", en: "Urban", te: "పట్టణ" },
      ],
      required: true,
    });
  }
  if (hints?.bpl || /\bbpl\b|below poverty line|ration card/i.test(text)) {
    fields.push({
      key: "bpl_ration_number",
      labelEn: "BPL / Ration Card Number",
      labelTe: "BPL / రేషన్ కార్డు సంఖ్య",
      type: "text",
      required: Boolean(hints?.bpl),
    });
  }
  if (hints?.disability || /disability|disabled|differently abled|udid/i.test(text)) {
    fields.push({
      key: "disability_udid",
      labelEn: "Disability Certificate / UDID Number",
      labelTe: "దివ్యాంగ సర్టిఫికెట్ / UDID సంఖ్య",
      type: "text",
      required: Boolean(hints?.disability),
    });
  }
  if (scheme.category === "agriculture" || /\bfarmer\b|\bkisan\b|\bacre\b|\bland\b/i.test(text)) {
    fields.push({
      key: "land_holding_acres",
      labelEn: "Cultivable landholding (acres)",
      labelTe: "సాగు భూమి విస్తీర్ణం (ఎకరాలు)",
      type: "number",
      required: false,
    });
  }
  if (scheme.category === "education" || /\bstudent\b|\bscholarship\b|\bcollege\b|\bschool\b/i.test(text)) {
    fields.push({
      key: "institution_name",
      labelEn: "School / College / Institution name",
      labelTe: "పాఠశాల / కళాశాల / సంస్థ పేరు",
      type: "text",
      required: false,
    });
  }
  return fields;
}
