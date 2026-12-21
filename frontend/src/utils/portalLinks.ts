import type { Scheme } from "../types";

export type ApplyMode = "online" | "offline" | "myscheme";

export interface PortalLinks {
  /** Verified https:// .gov.in or .nic.in application webpage (never guessed, never a PDF, never myscheme.gov.in). */
  applyUrl: string | null;
  /** Reference scheme page on myscheme.gov.in (or fallback official_url). */
  myschemeUrl: string | null;
  /** Optional official PDF notification / guideline URL. */
  guidelinePdfUrl: string | null;
  /** Determined apply button mode. */
  mode: ApplyMode;
  /** True when the user must click Apply Now on the MyScheme page to reach the application site. */
  needsMyschemeHop: boolean;
}

export interface SchemeActionButton {
  tier: 1 | 2 | 3 | 4;
  url: string;
  labelEn: string;
  labelTe: string;
}

const FORM_HINT_RE =
  /(apply|register|registration|login|sign[-_ ]?up|signup|application|enroll|enrolment|form|otr|submit)/i;

const OFFLINE_RE =
  /\b(offline|in[- ]person|visit the (nearest|office|concerned|district|block|taluka|panchayat)|submit (the )?(application|form) (to|at) the|hard copy|physically|application form from the office)\b/i;

function safeHttpUrl(url?: string | null): string | null {
  if (!url) return null;
  let trimmed = url.trim();
  if (!trimmed) return null;
  const extMatch = trimmed.match(/chrome-extension:\/\/[^/]+\/(https?:\/\/.+)/i);
  if (extMatch) trimmed = extMatch[1];
  if (/^(blob|javascript|data|chrome-extension):/i.test(trimmed)) return null;
  if (/^www\./i.test(trimmed)) trimmed = `https://${trimmed}`;
  return /^https?:\/\//i.test(trimmed) ? trimmed : null;
}

function isPdfUrl(url: string): boolean {
  const path = url.split("?")[0].split("#")[0].toLowerCase();
  return path.endsWith(".pdf");
}

function isOfficialGovDomain(url: string): boolean {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return host.endsWith(".gov.in") || host === "gov.in" || host.endsWith(".nic.in") || host === "nic.in";
  } catch {
    return false;
  }
}

function isMyschemeUrl(url: string): boolean {
  return /myscheme\.gov\.in/i.test(url);
}

function isVerifiedNonMyschemeGovUrl(url: string | null): url is string {
  if (!url) return false;
  if (!url.toLowerCase().startsWith("https://")) return false;
  if (isPdfUrl(url)) return false;
  if (isMyschemeUrl(url)) return false;
  return isOfficialGovDomain(url);
}

export function resolvePortalLinks(
  scheme: Pick<Scheme, "applyUrl" | "apply_url" | "apply_url_type" | "apply_mode" | "official_url" | "officialUrl" | "source_meta" | "steps" | "slug">,
): PortalLinks {
  const rawMyscheme = safeHttpUrl(scheme.source_meta?.myscheme_url ?? scheme.official_url);
  const myschemeUrl =
    rawMyscheme && isMyschemeUrl(rawMyscheme)
      ? rawMyscheme
      : scheme.slug
        ? `https://www.myscheme.gov.in/schemes/${encodeURIComponent(scheme.slug)}`
        : rawMyscheme;

  const candVerified = safeHttpUrl(scheme.applyUrl);
  const rawApply = safeHttpUrl(scheme.apply_url);
  const applyUrl = isVerifiedNonMyschemeGovUrl(candVerified)
    ? candVerified
    : isVerifiedNonMyschemeGovUrl(rawApply)
      ? rawApply
      : null;

  const guidelinePdfUrl = rawApply && isPdfUrl(rawApply) ? rawApply : null;

  let mode: ApplyMode;
  if (applyUrl) {
    mode = "online";
  } else if (scheme.apply_mode === "offline") {
    mode = "offline";
  } else {
    const stepsText = (scheme.steps ?? []).map((st) => `${st.title} ${st.detail}`).join(" ");
    if (OFFLINE_RE.test(stepsText) && !/\b(online|portal|website|register|login)\b/i.test(stepsText)) {
      mode = "offline";
    } else {
      mode = "myscheme";
    }
  }

  return {
    applyUrl,
    myschemeUrl,
    guidelinePdfUrl,
    mode,
    needsMyschemeHop: mode === "myscheme" && Boolean(myschemeUrl),
  };
}

/**
 * Always returns a working official government URL button in strict 4-step order:
 * 1. applyUrl (application form)      -> "Apply Now"
 * 2. officialUrl (official website)   -> "Visit Official Website"
 * 3. MyScheme URL / slug              -> "View on MyScheme"
 * 4. https://www.myscheme.gov.in      -> "Find on MyScheme"
 */
export function resolveActionButton(
  scheme: Pick<Scheme, "applyUrl" | "apply_url" | "apply_url_type" | "apply_mode" | "official_url" | "officialUrl" | "source_meta" | "steps" | "slug">,
): SchemeActionButton {
  const candApply = safeHttpUrl(scheme.applyUrl) ?? safeHttpUrl(scheme.apply_url);
  const candOfficial = safeHttpUrl(scheme.officialUrl) ?? safeHttpUrl(scheme.official_url);
  const isFormType = scheme.apply_url_type === "form" || (candApply ? FORM_HINT_RE.test(candApply) : false);

  // 1. Verified direct application form URL
  if (isVerifiedNonMyschemeGovUrl(candApply) && isFormType) {
    return {
      tier: 1,
      url: candApply,
      labelEn: "Apply Now",
      labelTe: "ఇప్పుడే దరఖాస్తు చేయండి",
    };
  }

  // 2. Official scheme website (.gov.in / .nic.in, non-myscheme, non-PDF)
  if (isVerifiedNonMyschemeGovUrl(candApply)) {
    return {
      tier: 2,
      url: candApply,
      labelEn: "Visit Official Website",
      labelTe: "అధికారిక వెబ్‌సైట్‌ను సందర్శించండి",
    };
  }
  if (isVerifiedNonMyschemeGovUrl(candOfficial)) {
    return {
      tier: 2,
      url: candOfficial,
      labelEn: "Visit Official Website",
      labelTe: "అధికారిక వెబ్‌సైట్‌ను సందర్శించండి",
    };
  }

  // 3. Scheme's MyScheme page from saved URL or slug
  const savedMyscheme = safeHttpUrl(scheme.source_meta?.myscheme_url ?? scheme.official_url);
  if (savedMyscheme && isMyschemeUrl(savedMyscheme)) {
    return {
      tier: 3,
      url: savedMyscheme,
      labelEn: "View on MyScheme",
      labelTe: "MyScheme‌లో చూడండి",
    };
  }
  const slug = (scheme.slug || "").trim();
  if (slug && !slug.includes(" ")) {
    return {
      tier: 3,
      url: `https://www.myscheme.gov.in/schemes/${encodeURIComponent(slug)}`,
      labelEn: "View on MyScheme",
      labelTe: "MyScheme‌లో చూడండి",
    };
  }

  // 4. Fallback if even slug is missing
  return {
    tier: 4,
    url: "https://www.myscheme.gov.in",
    labelEn: "Find on MyScheme",
    labelTe: "MyScheme‌లో కనుగొనండి",
  };
}

export function resolveSavedPortalLinks(officialApplyUrl?: string | null, myschemeUrl?: string | null): PortalLinks {
  const rawApply = safeHttpUrl(officialApplyUrl);
  const myUrl = safeHttpUrl(myschemeUrl);
  const applyUrl = isVerifiedNonMyschemeGovUrl(rawApply) ? rawApply : null;
  const guidelinePdfUrl = rawApply && isPdfUrl(rawApply) ? rawApply : null;
  return {
    applyUrl,
    myschemeUrl: myUrl,
    guidelinePdfUrl,
    mode: applyUrl ? "online" : "myscheme",
    needsMyschemeHop: !applyUrl && Boolean(myUrl),
  };
}
