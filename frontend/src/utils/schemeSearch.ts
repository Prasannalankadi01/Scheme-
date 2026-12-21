import { api } from "../services/api";
import type { Lang } from "../types";

const CACHE_LIMIT = 256;
const SUCCESS_CACHE_MS = 5 * 60 * 1000;
const FAILURE_CACHE_MS = 30 * 1000;

interface CachedQuery {
  value: string;
  expiresAt: number;
}

const translatedQueries = new Map<string, CachedQuery>();
const inFlightQueries = new Map<string, Promise<string>>();

function cacheQuery(key: string, value: string, ttl: number) {
  translatedQueries.delete(key);
  translatedQueries.set(key, { value, expiresAt: Date.now() + ttl });
  if (translatedQueries.size > CACHE_LIMIT) {
    const oldest = translatedQueries.keys().next().value;
    if (oldest !== undefined) translatedQueries.delete(oldest);
  }
}

export function resolveSchemeSearchQuery(query: string, lang: Lang): Promise<string> {
  const text = query.trim();
  if (!text || lang === "en") return Promise.resolve(text);

  const key = `${lang}\u0000${text}`;
  const cached = translatedQueries.get(key);
  if (cached && cached.expiresAt > Date.now()) {
    cacheQuery(key, cached.value, cached.expiresAt - Date.now());
    return Promise.resolve(cached.value);
  }
  if (cached) translatedQueries.delete(key);

  const pending = inFlightQueries.get(key);
  if (pending) return pending;

  const request = api.translate([text], "en", lang)
    .then(({ translations }) => {
      const translated = translations[0]?.trim() || text;
      cacheQuery(key, translated, SUCCESS_CACHE_MS);
      return translated;
    })
    .catch((error: unknown) => {
      console.warn("Scheme search query translation failed; using the original query.", error);
      cacheQuery(key, text, FAILURE_CACHE_MS);
      return text;
    })
    .finally(() => inFlightQueries.delete(key));
  inFlightQueries.set(key, request);
  return request;
}
