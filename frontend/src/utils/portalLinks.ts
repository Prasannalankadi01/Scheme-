import type { Scheme } from "../types";

export interface PortalLinks {
  /** Real application portal / department URL when available (not myscheme.gov.in). */
  applyUrl: string | null;
  /** Reference scheme page on myscheme.gov.in (or fallback official_url). */
  myschemeUrl: string | null;
  /** True when the user must click Apply Now on the MyScheme page to reach the application site. */
  needsMyschemeHop: boolean;
}

function safeHttpUrl(url?: string | null): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : null;
}

export function resolvePortalLinks(scheme: Pick<Scheme, "apply_url" | "official_url" | "source_meta">): PortalLinks {
  const myschemeUrl = safeHttpUrl(scheme.source_meta?.myscheme_url ?? scheme.official_url);
  const rawApply = safeHttpUrl(scheme.apply_url);
  const isMyscheme = rawApply ? /myscheme\.gov\.in/i.test(rawApply) : false;
  const applyUrl = rawApply && !isMyscheme ? rawApply : null;

  return {
    applyUrl,
    myschemeUrl,
    needsMyschemeHop: !applyUrl && Boolean(myschemeUrl),
  };
}

export function resolveSavedPortalLinks(officialApplyUrl?: string | null, myschemeUrl?: string | null): PortalLinks {
  const applyUrl = safeHttpUrl(officialApplyUrl);
  const myUrl = safeHttpUrl(myschemeUrl);
  return {
    applyUrl,
    myschemeUrl: myUrl,
    needsMyschemeHop: !applyUrl && Boolean(myUrl),
  };
}
