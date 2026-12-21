import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { translateKey, type Key } from "../i18n";
import { getLanguageMeta, isLang } from "../languages";
import { api } from "../services/api";
import type { AuthUser, Lang, Message, Profile, Scheme } from "../types";

const INCOME_MAP: Record<string, number> = {
  below_100000: 100000,
  "100000_250000": 250000,
  "250000_500000": 500000,
  "500000_800000": 800000,
  above_800000: 1000000,
};

export const PROFILE_EXTRA_KEY = "profile_extra_v1";

function extrasStorageKey(userId?: number | null): string {
  return userId != null ? `${PROFILE_EXTRA_KEY}_u${userId}` : `${PROFILE_EXTRA_KEY}_guest`;
}

export function readProfileExtras(userId?: number | null): Partial<Profile> {
  try {
    const raw =
      localStorage.getItem(extrasStorageKey(userId)) ??
      localStorage.getItem(PROFILE_EXTRA_KEY);
    return raw ? (JSON.parse(raw) as Partial<Profile>) : {};
  } catch {
    return {};
  }
}

export function saveProfileExtras(extras: Partial<Profile>, userId?: number | null) {
  try {
    const serialized = JSON.stringify(extras);
    localStorage.setItem(extrasStorageKey(userId), serialized);
  } catch {
    /* ignore */
  }
}

export function authUserToProfile(user: AuthUser): Profile {
  const extras = readProfileExtras(user.id);
  let parsedIncome: number | null = null;
  if (user.annual_income_range) {
    if (user.annual_income_range in INCOME_MAP) {
      parsedIncome = INCOME_MAP[user.annual_income_range];
    } else if (/^\d+$/.test(user.annual_income_range.trim())) {
      parsedIncome = Number(user.annual_income_range.trim());
    }
  }
  return {
    age: user.age,
    state: user.state,
    district: user.district,
    occupation: user.occupation_category,
    annual_income: parsedIncome,
    education: extras.education ?? null,
    category: extras.category ?? null,
    gender: user.gender,
    disability_status: extras.disability_status ?? null,
    land_owned_acres: extras.land_owned_acres ?? null,
    tenant_farmer: extras.tenant_farmer ?? null,
    student_class: extras.student_class ?? null,
    institution_type: extras.institution_type ?? null,
    last_exam_percentage: extras.last_exam_percentage ?? null,
    fisheries_society_registered: extras.fisheries_society_registered ?? null,
    owns_boat: extras.owns_boat ?? null,
    needs: extras.needs ?? [],
  };
}

export const emptyProfile: Profile = {
  age: null,
  state: null,
  district: null,
  occupation: null,
  annual_income: null,
  education: null,
  category: null,
  gender: null,
  disability_status: null,
  land_owned_acres: null,
  tenant_farmer: null,
  student_class: null,
  institution_type: null,
  last_exam_percentage: null,
  fisheries_society_registered: null,
  owns_boat: null,
  needs: [],
};

function read<T>(store: () => Storage, key: string, fallback: T): T {
  try {
    const value = store().getItem(key);
    return value ? (JSON.parse(value) as T) : fallback;
  } catch {
    return fallback;
  }
}

function readLang(): Lang {
  try {
    const raw = localStorage.getItem("lang");
    if (!raw) return "en";
    if (isLang(raw)) return raw;
    const parsed = JSON.parse(raw);
    return isLang(parsed) ? parsed : "en";
  } catch {
    return "en";
  }
}

function write(store: () => Storage, key: string, value: unknown) {
  try {
    if (value === null) store().removeItem(key);
    else store().setItem(key, JSON.stringify(value));
  } catch {
    /* storage can be blocked; the app still works */
  }
}

function hashText(text: string): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `${(h >>> 0).toString(36)}_${text.length}`;
}

const local = () => localStorage;
const session = () => sessionStorage;
const CACHE_PREFIX = "tr_v1_";
const MAX_LOCAL_CACHE_ENTRIES = 1500;
const BATCH_SIZE = 80;

function loadLangCache(lang: Lang): Record<string, string> {
  if (lang === "en") return {};
  return read<Record<string, string>>(local, `${CACHE_PREFIX}${lang}`, {});
}

function useAppState() {
  const [lang, setLangState] = useState<Lang>(() => readLang());
  const [dark, setDark] = useState(() => read(local, "dark", true));
  const [consent, setConsent] = useState(() => read<Profile | null>(local, "profile", null) !== null);
  const [guestProfile, setGuestProfile] = useState<Profile>(() =>
    read(session, "profile", read(local, "profile", emptyProfile)),
  );
  const [authProfile, setAuthProfile] = useState<Profile | null>(null);
  const [messages, setMessages] = useState<Message[]>(() => read(session, "chat", []));
  const [uploads, setUploads] = useState<Record<string, string>>(() => read(session, "docs", {}));
  const [savedSchemes, setSavedSchemes] = useState<Scheme[]>(() => read(local, "saved_schemes_v1", []));

  const toggleSavedScheme = useCallback((scheme: Scheme) => {
    setSavedSchemes((prev) => {
      const exists = prev.some((s) => s.id === scheme.id);
      return exists ? prev.filter((s) => s.id !== scheme.id) : [scheme, ...prev];
    });
  }, []);

  const unsaveScheme = useCallback((schemeId: string) => {
    setSavedSchemes((prev) => prev.filter((s) => s.id !== schemeId));
  }, []);

  const langPersistRef = useRef<((next: Lang) => void) | null>(null);
  const registerLanguagePersist = useCallback((fn: ((next: Lang) => void) | null) => {
    langPersistRef.current = fn;
  }, []);

  const applyLang = useCallback((next: Lang) => {
    setLangState(next);
  }, []);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    langPersistRef.current?.(next);
  }, []);

  const profile = authProfile ?? guestProfile;
  const setProfile = useCallback(
    (next: Profile) => {
      if (authProfile !== null) setAuthProfile(next);
      else setGuestProfile(next);
    },
    [authProfile],
  );

  const [, setTranslationTick] = useState(0);
  const cacheRef = useRef<Map<string, Record<string, string>>>(new Map());
  const queuedRef = useRef<Map<Lang, Set<string>>>(new Map());
  const inFlightRef = useRef<Set<string>>(new Set());
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    write(local, "lang", lang);
    const meta = getLanguageMeta(lang);
    document.documentElement.lang = meta.code;
    document.documentElement.dir = meta.dir;
  }, [lang]);
  useEffect(() => {
    write(local, "dark", dark);
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  useEffect(() => {
    write(session, "profile", guestProfile);
    write(local, "profile", consent ? guestProfile : null);
  }, [guestProfile, consent]);
  useEffect(() => { write(session, "chat", messages); }, [messages]);
  useEffect(() => { write(session, "docs", uploads); }, [uploads]);
  useEffect(() => { write(local, "saved_schemes_v1", savedSchemes); }, [savedSchemes]);

  const getLangStore = useCallback((target: Lang): Record<string, string> => {
    let store = cacheRef.current.get(target);
    if (!store) {
      store = loadLangCache(target);
      cacheRef.current.set(target, store);
    }
    return store;
  }, []);

  const flushTranslations = useCallback(() => {
    timerRef.current = null;
    for (const [targetLang, set] of queuedRef.current.entries()) {
      if (set.size === 0) continue;
      const items = Array.from(set);
      set.clear();
      for (let i = 0; i < items.length; i += BATCH_SIZE) {
        const chunk = items.slice(i, i + BATCH_SIZE);
        api
          .translate(chunk, targetLang)
          .then(({ translations }) => {
            const store = getLangStore(targetLang);
            let changed = false;
            chunk.forEach((src, idx) => {
              const dst = translations[idx];
              const key = hashText(src);
              inFlightRef.current.delete(`${targetLang}:${key}`);
              if (dst && dst !== src) {
                store[key] = dst;
                changed = true;
              }
            });
            if (changed) {
              const entries = Object.entries(store);
              const trimmed = entries.length > MAX_LOCAL_CACHE_ENTRIES
                ? Object.fromEntries(entries.slice(-MAX_LOCAL_CACHE_ENTRIES))
                : store;
              cacheRef.current.set(targetLang, trimmed);
              write(local, `${CACHE_PREFIX}${targetLang}`, trimmed);
              setTranslationTick((v) => v + 1);
            }
          })
          .catch(() => {
            chunk.forEach((src) => {
              inFlightRef.current.delete(`${targetLang}:${hashText(src)}`);
            });
          });
      }
    }
  }, [getLangStore]);

  const translateText = useCallback(
    (source: string): string => {
      const text = source.trim();
      if (!text || lang === "en") return source;
      const key = hashText(text);
      const store = getLangStore(lang);
      if (store[key]) return store[key];

      const flightKey = `${lang}:${key}`;
      if (!inFlightRef.current.has(flightKey)) {
        inFlightRef.current.add(flightKey);
        let q = queuedRef.current.get(lang);
        if (!q) {
          q = new Set();
          queuedRef.current.set(lang, q);
        }
        q.add(text);
        if (timerRef.current === null) {
          timerRef.current = window.setTimeout(flushTranslations, 40);
        }
      }
      return source;
    },
    [lang, getLangStore, flushTranslations],
  );

  const t = (key: Key) => translateKey(lang, key);

  /** Picks a local language-suffixed field, else translates UI text on demand and caches. */
  const pick = <T extends object>(item: T, field: keyof T & string): string => {
    const record = item as Record<string, unknown>;
    const localized = record[`${field}_${lang}`];
    if (typeof localized === "string" && localized.trim()) return localized;
    const base = String(record[field] || "");
    if (!base || lang === "en") return base;
    return translateText(base);
  };

  const pickLocalized = <T extends object>(item: T, field: keyof T & string): string => {
    const value = (item as Record<string, unknown>)[field];
    return typeof value === "string" ? value : "";
  };

  return {
    lang,
    setLang,
    applyLang,
    registerLanguagePersist,
    dark,
    setDark,
    consent,
    setConsent,
    profile,
    setProfile,
    setAuthProfile,
    messages,
    setMessages,
    uploads,
    setUploads,
    savedSchemes,
    toggleSavedScheme,
    unsaveScheme,
    t,
    pick,
    pickLocalized,
    translateText,
  };
}

const Context = createContext<ReturnType<typeof useAppState> | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  return <Context.Provider value={useAppState()}>{children}</Context.Provider>;
}

export function useApp() {
  const value = useContext(Context);
  if (!value) throw new Error("useApp must be used inside AppProvider");
  return value;
}
