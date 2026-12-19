import { Eye, EyeOff, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import { LANGUAGES } from "../languages";
import type { Lang } from "../types";
import {
  evaluatePassword,
  formatAuthError,
  GENDER_OPTIONS,
  INCOME_RANGES,
  isValidEmail,
  normalizeIndianMobile,
  OCCUPATION_OPTIONS,
  STATES_28_LIST,
  UTS_8_LIST,
} from "../utils/authHelpers";

export default function Signup() {
  const { t, lang, pick } = useApp();
  const { signup } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [mobile, setMobile] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [preferredLang, setPreferredLang] = useState<Lang>(lang);
  const [showPassword, setShowPassword] = useState(false);

  const [age, setAge] = useState("");
  const [gender, setGender] = useState("");
  const [stateVal, setStateVal] = useState("");
  const [district, setDistrict] = useState("");
  const [occupation, setOccupation] = useState("");
  const [incomeRange, setIncomeRange] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const pwCheck = evaluatePassword(password);
  const strengthLabel =
    pwCheck.strength === "strong"
      ? t("passwordStrengthStrong")
      : pwCheck.strength === "fair"
        ? t("passwordStrengthFair")
        : t("passwordStrengthWeak");
  const strengthBarClass =
    pwCheck.strength === "strong"
      ? "bg-india-green w-full"
      : pwCheck.strength === "fair"
        ? "bg-saffron w-2/3"
        : "bg-rose-500 w-1/3";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");

    const trimmedName = fullName.trim();
    if (trimmedName.length < 2) return setError(t("errRequired"));

    const trimmedEmail = email.trim();
    const trimmedMobile = mobile.trim();
    if (!trimmedEmail && !trimmedMobile) return setError(t("errContactRequired"));
    if (trimmedEmail && !isValidEmail(trimmedEmail)) return setError(t("errContactRequired"));
    if (trimmedMobile && !normalizeIndianMobile(trimmedMobile)) return setError(t("errPhone"));

    if (pwCheck.tooLong) return setError(t("errPasswordTooLong"));
    if (!pwCheck.valid) return setError(t("errPasswordPolicy"));
    if (password !== confirmPassword) return setError(t("errPasswordMismatch"));

    let parsedAge: number | null = null;
    if (age.trim()) {
      const n = Number(age);
      if (!Number.isInteger(n) || n < 1 || n > 120) return setError(t("errAge"));
      parsedAge = n;
    }

    setBusy(true);
    try {
      await signup({
        full_name: trimmedName,
        email: trimmedEmail || null,
        mobile_number: trimmedMobile || null,
        password,
        confirm_password: confirmPassword,
        preferred_language: preferredLang,
        age: parsedAge,
        gender: gender || null,
        state: stateVal || null,
        district: district.trim() || null,
        occupation_category: occupation || null,
        annual_income_range: incomeRange || null,
      });
      navigate("/profile", { replace: true });
    } catch (err) {
      setError(formatAuthError(err, t, "signup"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-xl">
      <form className="glass space-y-5 p-6" onSubmit={onSubmit} noValidate>
        <div className="space-y-1 text-start">
          <h1 className="text-2xl font-extrabold">{t("signupTitle")}</h1>
          <p className="text-sm opacity-75">{t("signupSubtitle")}</p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200"
          >
            {error}
          </div>
        )}

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("fullName")} *</span>
          <input
            className="field"
            type="text"
            autoComplete="name"
            maxLength={120}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            required
          />
        </label>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("emailOptionalLabel")}</span>
            <input
              className="field"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("mobileOptionalLabel")}</span>
            <input
              className="field"
              type="tel"
              autoComplete="tel"
              placeholder="9876543210"
              value={mobile}
              onChange={(e) => setMobile(e.target.value)}
            />
          </label>
        </div>
        <p className="-mt-2 text-start text-xs opacity-70">{t("contactHint")}</p>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("passwordLabel")} *</span>
            <div className="relative">
              <input
                className="field pe-11"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? t("hidePassword") : t("showPassword")}
                className="absolute inset-y-0 end-2 flex items-center px-1.5 text-slate-500 hover:text-ink dark:text-slate-300 dark:hover:text-white"
              >
                {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("confirmPasswordLabel")} *</span>
            <input
              className="field"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
          </label>
        </div>

        <div className="space-y-1 text-start">
          {password && (
            <div className="space-y-1">
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                <div className={`h-full transition-all ${strengthBarClass}`} />
              </div>
              <p className="text-xs font-medium opacity-80">{strengthLabel}</p>
            </div>
          )}
          <p className="text-xs opacity-70">{t("passwordGuidance")}</p>
        </div>

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("preferredLanguageLabel")}</span>
          <select
            className="field"
            value={preferredLang}
            onChange={(e) => setPreferredLang(e.target.value as Lang)}
          >
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>
        </label>

        <div className="space-y-4 border-t border-slate-200 pt-4 dark:border-white/10">
          <h2 className="text-start text-sm font-bold opacity-80">{t("optionalProfileHeading")}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("age")}</span>
              <input
                className="field"
                type="number"
                min={1}
                max={120}
                value={age}
                onChange={(e) => setAge(e.target.value)}
              />
            </label>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("gender")}</span>
              <select className="field" value={gender} onChange={(e) => setGender(e.target.value)}>
                <option value="">{t("select")}</option>
                {GENDER_OPTIONS.map(([val, en]) => (
                  <option key={val} value={val}>
                    {pick({ label: en }, "label")}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("state")}</span>
              <select className="field" value={stateVal} onChange={(e) => setStateVal(e.target.value)}>
                <option value="">{t("select")}</option>
                <optgroup label="States (28)">
                  {STATES_28_LIST.map((s) => (
                    <option key={s} value={s}>
                      {pick({ label: s }, "label")}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Union Territories (8)">
                  {UTS_8_LIST.map((s) => (
                    <option key={s} value={s}>
                      {pick({ label: s }, "label")}
                    </option>
                  ))}
                </optgroup>
              </select>
            </label>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("district")}</span>
              <input
                className="field"
                maxLength={60}
                value={district}
                onChange={(e) => setDistrict(e.target.value)}
              />
            </label>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("occupationCategoryLabel")}</span>
              <select className="field" value={occupation} onChange={(e) => setOccupation(e.target.value)}>
                <option value="">{t("select")}</option>
                {OCCUPATION_OPTIONS.map(([val, en]) => (
                  <option key={val} value={val}>
                    {pick({ label: en }, "label")}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("annualIncomeRangeLabel")}</span>
              <select className="field" value={incomeRange} onChange={(e) => setIncomeRange(e.target.value)}>
                <option value="">{t("select")}</option>
                {INCOME_RANGES.map(([val, key]) => (
                  <option key={val} value={val}>
                    {t(key)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <button type="submit" disabled={busy} className="btn-primary w-full">
          <UserPlus size={16} />
          {busy ? t("signingUp") : t("signupButton")}
        </button>

        <div className="flex flex-col gap-2 text-center text-sm">
          <p className="opacity-80">
            {t("haveAccountPrompt")}{" "}
            <Link to="/login" className="font-semibold text-saffron underline">
              {t("loginNav")}
            </Link>
          </p>
          <Link to="/schemes" className="btn-ghost w-full">
            {t("continueAsGuest")}
          </Link>
        </div>
      </form>
    </div>
  );
}
