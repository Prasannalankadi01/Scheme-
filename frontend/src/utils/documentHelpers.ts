import type { Scheme, StoredDocument } from "../types";

export interface RawSchemeDoc {
  id: string;
  name: string;
  optional?: boolean;
  required?: boolean;
  mandatory?: boolean;
}

export interface NormalizedDocGroup {
  key: string;
  canonicalKey: string;
  group: "required" | "conditional";
  isAlternative: boolean;
  alternativeOptions?: string[];
  displayName: string;
  members: RawSchemeDoc[];
  conditionalHint?: string;
  conditionalHintTe?: string;
}

const CANONICAL_RULES: { key: string; pattern: RegExp }[] = [
  { key: "aadhaar", pattern: /\b(aadhaar|aadhar|uidai|uid)\b/i },
  { key: "pan", pattern: /\b(pan card|pan number|\bpan\b)\b/i },
  { key: "income_cert", pattern: /\b(income certificate|income proof|salary slip)\b/i },
  { key: "caste_cert", pattern: /\b(caste certificate|community certificate|sc\/st|obc|ews certificate|category certificate)\b/i },
  { key: "disability_cert", pattern: /\b(disability certificate|udid|handicap|differently abled|pwd certificate)\b/i },
  { key: "domicile", pattern: /\b(domicile|residence certificate|nativity|residential proof|address proof)\b/i },
  { key: "ration_card", pattern: /\b(ration card|bpl card|food security card)\b/i },
  { key: "bank_passbook", pattern: /\b(bank passbook|bank account|cancelled cheque|ifsc|bank details)\b/i },
  { key: "photo", pattern: /\b(passport.?size|photograph|photo)\b/i },
  { key: "birth_cert", pattern: /\b(birth certificate|age proof|date of birth)\b/i },
  { key: "education_cert", pattern: /\b(marksheet|mark sheet|bonafide|student id|school certificate|college id|degree certificate|admission letter|transfer certificate)\b/i },
  { key: "land_record", pattern: /\b(land record|patta|khata|khasra|pahani|ror|adangal|7\/12|land ownership)\b/i },
  { key: "widow_cert", pattern: /\b(widow certificate|death certificate of husband|spouse death)\b/i },
  { key: "marriage_cert", pattern: /\b(marriage certificate|nikahnama)\b/i },
  { key: "voter_id", pattern: /\b(voter id|epic card|election card)\b/i },
];

const CONDITIONAL_PATTERNS: { pattern: RegExp; hintEn: string; hintTe: string }[] = [
  {
    pattern: /\b(caste|community|sc\/st|obc|ews|minority|tribal|category certificate)\b/i,
    hintEn: "Only for reserved / applicable categories",
    hintTe: "రిజర్వ్‌డ్ / వర్తించే వర్గాలకు మాత్రమే",
  },
  {
    pattern: /\b(disability|udid|differently abled|pwd|handicap|divyang)\b/i,
    hintEn: "Only for persons with disability",
    hintTe: "దివ్యాంగులకు మాత్రమే",
  },
  {
    pattern: /\b(if applicable|wherever applicable|optional|if any|if available|in case of)\b/i,
    hintEn: "Only if applicable to your situation",
    hintTe: "మీ పరిస్థితికి వర్తిస్తే మాత్రమే",
  },
  {
    pattern: /\b(bpl|below poverty|ration card)\b/i,
    hintEn: "Only if applying under BPL / ration card category",
    hintTe: "BPL / రేషన్ కార్డు వర్గం కింద దరఖాస్తు చేస్తే మాత్రమే",
  },
  {
    pattern: /\b(widow|divorce|single woman|death certificate)\b/i,
    hintEn: "Only if applicable",
    hintTe: "వర్తిస్తే మాత్రమే",
  },
  {
    pattern: /\b(land record|patta|khata|pahani|adangal|7\/12|lease)\b/i,
    hintEn: "Only if required for landowner / tenant applicants",
    hintTe: "భూమి యజమాని / కౌలుదారు దరఖాస్తుదారులకు మాత్రమే",
  },
  {
    pattern: /\b(ex-servicemen|defence|defense|freedom fighter)\b/i,
    hintEn: "Only for eligible special category applicants",
    hintTe: "ప్రత్యేక వర్గ దరఖాస్తుదారులకు మాత్రమే",
  },
];

export function canonicalDocKey(doc: { id?: string; name?: string }): string {
  const combined = `${doc.id ?? ""} ${doc.name ?? ""}`.trim();
  for (const rule of CANONICAL_RULES) {
    if (rule.pattern.test(combined)) return rule.key;
  }
  const normalized = (doc.name || doc.id || "document")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return normalized || "document";
}

function isExplicitlyMandatory(doc: RawSchemeDoc): boolean {
  if (doc.mandatory === true || doc.required === true) return true;
  return /\b(mandatory|compulsory|must)\b/i.test(doc.name || "");
}

function detectConditional(doc: RawSchemeDoc): { hintEn: string; hintTe: string } | null {
  // Never move a mandatory official document out of Required!
  if (isExplicitlyMandatory(doc)) return null;
  if (doc.optional === true) {
    return {
      hintEn: "Only if applicable",
      hintTe: "వర్తిస్తే మాత్రమే",
    };
  }
  const text = doc.name || "";
  for (const rule of CONDITIONAL_PATTERNS) {
    if (rule.pattern.test(text)) {
      return { hintEn: rule.hintEn, hintTe: rule.hintTe };
    }
  }
  return null;
}

function splitAlternatives(name: string): string[] | null {
  const cleaned = name.trim();
  // Only split when the official scheme text clearly says "any one of" or uses " / " / " or "
  if (!/\b(any one of|either|or)\b|\s\/\s/i.test(cleaned)) return null;
  if (/\bsc\s*\/\s*st\b|\bbpl\s*\/\s*apl\b|\bschool\s*\/\s*college\b|\bid\s*\/\s*address\b/i.test(cleaned) && !/\bor\b|\bany one of\b/i.test(cleaned)) {
    return null;
  }
  const body = cleaned.replace(/^(any one of the following|any one of|either)[:\s-]*/i, "").trim();
  const parts = body
    .split(/\s+(?:or)\s+|\s*\/\s*|,\s*(?=[A-Z])/i)
    .map((p) => p.replace(/[().]+$/g, "").trim())
    .filter((p) => p.length >= 2);
  return parts.length >= 2 ? Array.from(new Set(parts)) : null;
}

/**
 * Group a scheme's documents into "Required" and "Only if applicable",
 * merge duplicates, detect "any one of these" alternatives, and never
 * drop any document the official scheme lists as mandatory.
 */
export function organizeSchemeDocuments(scheme: Scheme): {
  required: NormalizedDocGroup[];
  conditional: NormalizedDocGroup[];
} {
  const rawDocs: RawSchemeDoc[] = (scheme.documents || []) as RawSchemeDoc[];
  const byCanonical = new Map<string, NormalizedDocGroup>();

  for (const doc of rawDocs) {
    const cKey = canonicalDocKey(doc);
    const cond = detectConditional(doc);
    const altOptions = splitAlternatives(doc.name || "");
    const existing = byCanonical.get(cKey);

    if (existing) {
      // Merge duplicates; if any merged member is mandatory/required, keep the group Required.
      existing.members.push(doc);
      if (isExplicitlyMandatory(doc) || !cond) {
        existing.group = "required";
        existing.conditionalHint = undefined;
        existing.conditionalHintTe = undefined;
      }
      if (altOptions && (!existing.alternativeOptions || altOptions.length > existing.alternativeOptions.length)) {
        existing.isAlternative = true;
        existing.alternativeOptions = altOptions;
      }
      continue;
    }

    byCanonical.set(cKey, {
      key: doc.id,
      canonicalKey: cKey,
      group: cond ? "conditional" : "required",
      isAlternative: Boolean(altOptions),
      alternativeOptions: altOptions ?? undefined,
      displayName: doc.name,
      members: [doc],
      conditionalHint: cond?.hintEn,
      conditionalHintTe: cond?.hintTe,
    });
  }

  const all = Array.from(byCanonical.values());
  return {
    required: all.filter((g) => g.group === "required"),
    conditional: all.filter((g) => g.group === "conditional"),
  };
}

/**
 * Match a document group against already-uploaded documents (either in browser state
 * or saved in backend `documents` table) so a document uploaded once is reused across schemes.
 */
export function findReusableUpload(
  group: NormalizedDocGroup,
  uploads: Record<string, string>,
  savedDocs: StoredDocument[],
): { filename: string; docId?: number; status?: StoredDocument["status"]; reused: boolean; reviewReason?: string | null } | null {
  // 1. Direct match by any member id in browser uploads
  for (const m of group.members) {
    if (uploads[m.id]) {
      const saved = savedDocs.find((d) => d.doc_type_id === m.id);
      return {
        filename: uploads[m.id],
        docId: saved?.id,
        status: saved?.status,
        reviewReason: saved?.review_reason,
        reused: false,
      };
    }
  }
  // 2. Direct match by canonical key in browser uploads (reused from another scheme)
  const canonicalUploadKey = `__canon__:${group.canonicalKey}`;
  if (uploads[canonicalUploadKey]) {
    const saved = savedDocs.find(
      (d) => canonicalDocKey({ id: d.doc_type_id, name: d.doc_label }) === group.canonicalKey,
    );
    return {
      filename: uploads[canonicalUploadKey],
      docId: saved?.id,
      status: saved?.status,
      reviewReason: saved?.review_reason,
      reused: true,
    };
  }
  // 3. Match any saved document from backend with same doc_type_id or canonical type
  for (const saved of savedDocs) {
    const exactMember = group.members.some((m) => m.id === saved.doc_type_id);
    const sameCanonical =
      canonicalDocKey({ id: saved.doc_type_id, name: saved.doc_label }) === group.canonicalKey;
    if (exactMember || sameCanonical) {
      return {
        filename: saved.original_filename,
        docId: saved.id,
        status: saved.status,
        reviewReason: saved.review_reason,
        reused: !exactMember,
      };
    }
  }
  return null;
}

export function buildUploadEntriesForGroup(
  group: NormalizedDocGroup,
  filename: string,
): Record<string, string> {
  const entries: Record<string, string> = {
    [`__canon__:${group.canonicalKey}`]: filename,
  };
  for (const m of group.members) {
    entries[m.id] = filename;
  }
  return entries;
}
