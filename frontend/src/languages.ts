import type { Lang } from "./types";

export interface LanguageMeta {
  code: Lang;
  name: string;
  englishName: string;
  locale: string;
  dir: "ltr" | "rtl";
}

export const LANGUAGES: LanguageMeta[] = [
  { code: "en", name: "English", englishName: "English", locale: "en-IN", dir: "ltr" },
  { code: "te", name: "తెలుగు", englishName: "Telugu", locale: "te-IN", dir: "ltr" },
  { code: "hi", name: "हिन्दी", englishName: "Hindi", locale: "hi-IN", dir: "ltr" },
  { code: "ta", name: "தமிழ்", englishName: "Tamil", locale: "ta-IN", dir: "ltr" },
  { code: "kn", name: "ಕನ್ನಡ", englishName: "Kannada", locale: "kn-IN", dir: "ltr" },
  { code: "ml", name: "മലയാളം", englishName: "Malayalam", locale: "ml-IN", dir: "ltr" },
  { code: "bn", name: "বাংলা", englishName: "Bengali", locale: "bn-IN", dir: "ltr" },
  { code: "mr", name: "मराठी", englishName: "Marathi", locale: "mr-IN", dir: "ltr" },
  { code: "gu", name: "ગુજરાતી", englishName: "Gujarati", locale: "gu-IN", dir: "ltr" },
  { code: "pa", name: "ਪੰਜਾਬੀ", englishName: "Punjabi", locale: "pa-IN", dir: "ltr" },
  { code: "or", name: "ଓଡ଼ିଆ", englishName: "Odia", locale: "or-IN", dir: "ltr" },
  { code: "ur", name: "اردو", englishName: "Urdu", locale: "ur-IN", dir: "rtl" },
  { code: "as", name: "অসমীয়া", englishName: "Assamese", locale: "as-IN", dir: "ltr" },
];

const LANG_MAP = new Map<string, LanguageMeta>(LANGUAGES.map((l) => [l.code, l]));

export function isLang(value: unknown): value is Lang {
  return typeof value === "string" && LANG_MAP.has(value);
}

export function getLanguageMeta(code: Lang): LanguageMeta {
  return LANG_MAP.get(code) ?? LANGUAGES[0];
}
