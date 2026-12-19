import type { Key } from "../i18n";
import { ApiError } from "../services/api";

export const STATES_28_LIST = [
  "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa",
  "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
  "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
  "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
  "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
] as const;

export const UTS_8_LIST = [
  "Andaman and Nicobar Islands", "Chandigarh", "Dadra & Nagar Haveli and Daman & Diu",
  "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
] as const;

export const INCOME_RANGES: [string, Key][] = [
  ["below_100000", "incomeBelow1L"],
  ["100000_250000", "income1LTo25L"],
  ["250000_500000", "income25LTo5L"],
  ["500000_800000", "income5LTo8L"],
  ["above_800000", "incomeAbove8L"],
];

export const OCCUPATION_OPTIONS: [string, string][] = [
  ["student", "Student"],
  ["farmer", "Farmer"],
  ["self_employed", "Self-employed"],
  ["employee", "Employee"],
  ["unemployed", "Unemployed"],
  ["retired", "Retired"],
];

export const GENDER_OPTIONS: [string, string][] = [
  ["female", "Female"],
  ["male", "Male"],
  ["other", "Other"],
];

export function utf8ByteLength(value: string): number {
  return new TextEncoder().encode(value).length;
}

export function normalizeIndianMobile(raw: string): string | null {
  const cleaned = raw.trim().replace(/[\s\-()]/g, "");
  let digits = cleaned;
  if (digits.startsWith("+91")) digits = digits.slice(3);
  else if (digits.startsWith("91") && digits.length === 12) digits = digits.slice(2);
  else if (digits.startsWith("0") && digits.length === 11) digits = digits.slice(1);
  return /^[6-9]\d{9}$/.test(digits) ? digits : null;
}

export function isValidEmail(raw: string): boolean {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw.trim());
}

export function evaluatePassword(pw: string): {
  valid: boolean;
  tooLong: boolean;
  strength: "weak" | "fair" | "strong";
} {
  const bytes = utf8ByteLength(pw);
  const tooLong = bytes > 72;
  const hasLen = pw.length >= 8;
  const hasUpper = /[A-Z]/.test(pw);
  const hasLower = /[a-z]/.test(pw);
  const hasDigit = /\d/.test(pw);
  const hasSymbol = /[^A-Za-z0-9\s]/.test(pw);

  const score = [hasLen, hasUpper, hasLower, hasDigit, hasSymbol].filter(Boolean).length;
  const valid = !tooLong && score === 5;
  const strength: "weak" | "fair" | "strong" = valid
    ? "strong"
    : score >= 3 && pw.length >= 6 && !tooLong
      ? "fair"
      : "weak";
  return { valid, tooLong, strength };
}

export function formatAuthError(
  err: unknown,
  t: (k: Key) => string,
  mode: "login" | "signup" | "general" = "general",
): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return mode === "login" ? t("authInvalidCredentials") : err.message || t("sessionExpiredNotice");
    }
    if (err.status === 403) return t("authCsrfError");
    if (err.status === 409) return t("errDuplicateAccount");
    return err.message;
  }
  if (err instanceof TypeError) return t("authNetworkError");
  if (err instanceof Error && err.message) return err.message;
  return t("authNetworkError");
}
