import { AnimatePresence, motion } from "framer-motion";
import { Eye, EyeOff, KeyRound, Save } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import type { Key } from "../i18n";
import { LANGUAGES } from "../languages";
import { api } from "../services/api";
import type { AuthUser, Lang, Profile } from "../types";
import {
  evaluatePassword,
  formatAuthError,
  GENDER_OPTIONS,
  INCOME_RANGES,
  OCCUPATION_OPTIONS,
  STATES_28_LIST,
  UTS_8_LIST,
} from "../utils/authHelpers";

// [value, English, Telugu]
type Option = [string, string, string];
const STATES_28: Option[] = [
  ["Andhra Pradesh", "Andhra Pradesh", "ఆంధ్రప్రదేశ్"],
  ["Arunachal Pradesh", "Arunachal Pradesh", "అరుణాచల్ ప్రదేశ్"],
  ["Assam", "Assam", "అస్సాం"],
  ["Bihar", "Bihar", "బీహార్"],
  ["Chhattisgarh", "Chhattisgarh", "ఛత్తీస్‌గఢ్"],
  ["Goa", "Goa", "గోవా"],
  ["Gujarat", "Gujarat", "గుజరాత్"],
  ["Haryana", "Haryana", "హర్యానా"],
  ["Himachal Pradesh", "Himachal Pradesh", "హిమాచల్ ప్రదేశ్"],
  ["Jharkhand", "Jharkhand", "జార్ఖండ్"],
  ["Karnataka", "Karnataka", "కర్ణాటక"],
  ["Kerala", "Kerala", "కేరళ"],
  ["Madhya Pradesh", "Madhya Pradesh", "మధ్యప్రదేశ్"],
  ["Maharashtra", "Maharashtra", "మహారాష్ట్ర"],
  ["Manipur", "Manipur", "మణిపూర్"],
  ["Meghalaya", "Meghalaya", "మేఘాలయ"],
  ["Mizoram", "Mizoram", "మిజోరం"],
  ["Nagaland", "Nagaland", "నాగాలాండ్"],
  ["Odisha", "Odisha", "ఒడిశా"],
  ["Punjab", "Punjab", "పంజాబ్"],
  ["Rajasthan", "Rajasthan", "రాజస్థాన్"],
  ["Sikkim", "Sikkim", "సిక్కిం"],
  ["Tamil Nadu", "Tamil Nadu", "తమిళనాడు"],
  ["Telangana", "Telangana", "తెలంగాణ"],
  ["Tripura", "Tripura", "త్రిపుర"],
  ["Uttar Pradesh", "Uttar Pradesh", "ఉత్తర ప్రదేశ్"],
  ["Uttarakhand", "Uttarakhand", "ఉత్తరాఖండ్"],
  ["West Bengal", "West Bengal", "పశ్చిమ బెంగాల్"],
];
const UTS_8: Option[] = [
  ["Andaman and Nicobar Islands", "Andaman and Nicobar Islands", "అండమాన్ మరియు నికోబార్ దీవులు"],
  ["Chandigarh", "Chandigarh", "చండీగఢ్"],
  ["Dadra & Nagar Haveli and Daman & Diu", "Dadra & Nagar Haveli and Daman & Diu", "దాద్రా & నగర్ హవేలీ మరియు దమన్ & దియు"],
  ["Delhi", "Delhi", "ఢిల్లీ"],
  ["Jammu and Kashmir", "Jammu and Kashmir", "జమ్మూ మరియు కాశ్మీర్"],
  ["Ladakh", "Ladakh", "లడఖ్"],
  ["Lakshadweep", "Lakshadweep", "లక్షద్వీప్"],
  ["Puducherry", "Puducherry", "పుదుచ్చేరి"],
];
const options: Record<string, Option[]> = {
  state: [...STATES_28, ...UTS_8],
  occupation: [["student", "Student", "విద్యార్థి"], ["farmer", "Farmer", "రైతు"],
    ["self_employed", "Self-employed", "స్వయం ఉపాధి"], ["employee", "Employee", "ఉద్యోగి"],
    ["unemployed", "Unemployed", "నిరుద్యోగి"], ["retired", "Retired", "పదవీ విరమణ"]],
  education: [["school", "School", "పాఠశాల"], ["intermediate", "Intermediate", "ఇంటర్మీడియట్"],
    ["degree", "Degree", "డిగ్రీ"], ["postgraduate", "Postgraduate", "పోస్ట్ గ్రాడ్యుయేట్"]],
  category: [["general", "General", "జనరల్"], ["obc", "BC / OBC", "బీసీ"], ["sc", "SC", "ఎస్సీ"], ["st", "ST", "ఎస్టీ"]],
  gender: [["female", "Female", "స్త్రీ"], ["male", "Male", "పురుషుడు"], ["other", "Other", "ఇతర"]],
  needs: [["education", "Education", "విద్య"], ["agriculture", "Farming", "వ్యవసాయం"],
    ["health", "Health", "ఆరోగ్యం"], ["pension", "Pension", "పెన్షన్"], ["business", "Business", "వ్యాపారం"]],
};

function GuestProfileWizard() {
  const { t, pick, profile, setProfile, consent, setConsent } = useApp();
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Profile>(profile);
  const [error, setError] = useState<keyof Profile | null>(null);
  const label = ([, en, te]: Option) => pick({ label: en, label_te: te }, "label");
  const set = (key: keyof Profile, value: unknown) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setError(null);
  };

  const next = () => {
    const required: (keyof Profile)[][] = [["age", "state"], ["occupation", "annual_income"], []];
    const bad = required[step].find((key) => {
      const value = draft[key];
      if (value === null || value === "") return true;
      if (key === "age") return Number(value) < 1 || Number(value) > 120 || !Number.isInteger(value);
      return key === "annual_income" && (Number(value) < 0 || Number(value) > 1e9 || !Number.isInteger(value));
    });
    if (bad) return setError(bad);
    setStep(step + 1);
  };

  const number = (key: "age" | "annual_income", title: Key) => (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{t(title)}</span>
      <input className="field" type="number" min={0} inputMode="numeric" value={draft[key] ?? ""}
        aria-invalid={error === key} onChange={(e) => set(key, e.target.value === "" ? null : Number(e.target.value))} />
      {error === key && <span role="alert" className="text-sm text-rose-500">{t("required")}</span>}
    </label>
  );
  const select = (key: "state" | "occupation" | "education" | "category" | "gender", title: Key) => (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{t(title)}</span>
      <select className="field" value={draft[key] ?? ""} aria-invalid={error === key}
        onChange={(e) => set(key, e.target.value || null)}>
        <option value="">{t("select")}</option>
        {key === "state" ? (
          <>
            <optgroup label="States (28)">
              {STATES_28.map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)}
            </optgroup>
            <optgroup label="Union Territories (8)">
              {UTS_8.map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)}
            </optgroup>
          </>
        ) : (
          options[key].map((o) => <option key={o[0]} value={o[0]}>{label(o)}</option>)
        )}
      </select>
      {error === key && <span role="alert" className="text-sm text-rose-500">{t("required")}</span>}
    </label>
  );

  const review: [Key, string | number | null][] = [
    ["age", draft.age], ["state", draft.state], ["district", draft.district],
    ["occupation", draft.occupation], ["income", draft.annual_income], ["education", draft.education],
    ["category", draft.category], ["gender", draft.gender], ["needs", draft.needs.join(", ")],
  ];

  return (
    <form className="glass mx-auto max-w-xl p-6" noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (step < 3) return next();
        setProfile(draft);
        navigate("/schemes");
      }}>
      <div className="mb-6 h-2 overflow-hidden rounded-full bg-slate-300 dark:bg-white/10"
        role="progressbar" aria-valuenow={step + 1} aria-valuemin={1} aria-valuemax={4}>
        <motion.div className="h-full bg-gradient-to-r from-saffron to-emerald-brand" animate={{ width: `${(step + 1) * 25}%` }} />
      </div>
      <AnimatePresence mode="wait">
        <motion.div key={step} initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -30 }} className="space-y-4">
          {step === 0 && <>
            {number("age", "age")}
            {select("state", "state")}
            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("district")}</span>
              <input className="field" maxLength={60} value={draft.district ?? ""} onChange={(e) => set("district", e.target.value || null)} />
            </label>
          </>}
          {step === 1 && <>
            {select("occupation", "occupation")}
            {number("annual_income", "income")}
            {select("education", "education")}
          </>}
          {step === 2 && <>
            {select("gender", "gender")}
            {select("category", "category")}
            <fieldset>
              <legend className="mb-2 text-sm font-medium">{t("needs")}</legend>
              <div className="flex flex-wrap gap-2">
                {options.needs.map((o) => {
                  const on = draft.needs.includes(o[0]);
                  return (
                    <button type="button" key={o[0]} aria-pressed={on} className={on ? "btn-primary" : "btn-ghost"}
                      onClick={() => set("needs", on ? draft.needs.filter((n) => n !== o[0]) : [...draft.needs, o[0]])}>
                      {label(o)}
                    </button>
                  );
                })}
              </div>
            </fieldset>
          </>}
          {step === 3 && <>
            <h2 className="text-xl font-bold">{t("review")}</h2>
            <dl className="divide-y divide-slate-200 text-sm dark:divide-white/10">
              {review.map(([key, value]) => (
                <div key={key} className="flex justify-between gap-4 py-2">
                  <dt className="opacity-60">{t(key)}</dt><dd className="font-semibold">{value || value === 0 ? value : "—"}</dd>
                </div>
              ))}
            </dl>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              {t("consent")}
            </label>
          </>}
        </motion.div>
      </AnimatePresence>
      <div className="mt-6 flex justify-between gap-3">
        <button type="button" className="btn-ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>{t("back")}</button>
        <button type="submit" className="btn-primary">{t(step === 3 ? "save" : "next")}</button>
      </div>
    </form>
  );
}

function AuthenticatedProfile({ initialUser }: { initialUser: AuthUser }) {
  const { t, pick } = useApp();
  const { updateUserProfile } = useAuth();

  const [fullName, setFullName] = useState(initialUser.full_name);
  const [preferredLanguage, setPreferredLanguage] = useState<Lang>(initialUser.preferred_language);
  const [age, setAge] = useState(initialUser.age != null ? String(initialUser.age) : "");
  const [gender, setGender] = useState(initialUser.gender ?? "");
  const [stateVal, setStateVal] = useState(initialUser.state ?? "");
  const [district, setDistrict] = useState(initialUser.district ?? "");
  const [occupation, setOccupation] = useState(initialUser.occupation_category ?? "");
  const [incomeRange, setIncomeRange] = useState(initialUser.annual_income_range ?? "");
  const [emailDisplay, setEmailDisplay] = useState(initialUser.email ?? "");
  const [mobileDisplay, setMobileDisplay] = useState(initialUser.mobile_number ?? "");

  const [profileBusy, setProfileBusy] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileSaved, setProfileSaved] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState("");
  const [pwSuccess, setPwSuccess] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getProfile()
      .then(({ user: fresh }) => {
        if (!active) return;
        setFullName(fresh.full_name);
        setPreferredLanguage(fresh.preferred_language);
        setAge(fresh.age != null ? String(fresh.age) : "");
        setGender(fresh.gender ?? "");
        setStateVal(fresh.state ?? "");
        setDistrict(fresh.district ?? "");
        setOccupation(fresh.occupation_category ?? "");
        setIncomeRange(fresh.annual_income_range ?? "");
        setEmailDisplay(fresh.email ?? "");
        setMobileDisplay(fresh.mobile_number ?? "");
      })
      .catch(() => {
        /* Fallback to AuthContext user state already loaded */
      });
    return () => {
      active = false;
    };
  }, []);

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    setProfileError("");
    setProfileSaved(false);

    if (fullName.trim().length < 2) return setProfileError(t("errRequired"));
    let parsedAge: number | null = null;
    if (age.trim()) {
      const n = Number(age);
      if (!Number.isInteger(n) || n < 1 || n > 120) return setProfileError(t("errAge"));
      parsedAge = n;
    }

    setProfileBusy(true);
    try {
      await updateUserProfile({
        full_name: fullName.trim(),
        preferred_language: preferredLanguage,
        age: parsedAge,
        gender: gender || null,
        state: stateVal || null,
        district: district.trim() || null,
        occupation_category: occupation || null,
        annual_income_range: incomeRange || null,
      });
      setProfileSaved(true);
    } catch (err) {
      setProfileError(formatAuthError(err, t));
    } finally {
      setProfileBusy(false);
    }
  }

  async function handleChangePassword(e: FormEvent) {
    e.preventDefault();
    setPwError("");
    setPwSuccess(false);

    const check = evaluatePassword(newPassword);
    if (!currentPassword) return setPwError(t("errRequired"));
    if (check.tooLong) return setPwError(t("errPasswordTooLong"));
    if (!check.valid) return setPwError(t("errPasswordPolicy"));
    if (newPassword !== confirmPassword) return setPwError(t("errPasswordMismatch"));

    setPwBusy(true);
    try {
      await api.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPwSuccess(true);
    } catch (err) {
      setPwError(formatAuthError(err, t));
    } finally {
      setPwBusy(false);
    }
  }

  const hasCustomIncome =
    Boolean(incomeRange) && !INCOME_RANGES.some(([val]) => val === incomeRange);

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <form className="glass space-y-4 p-6" onSubmit={saveProfile} noValidate>
        <div className="space-y-1 text-start">
          <h1 className="text-2xl font-extrabold">{t("accountDetailsTitle")}</h1>
          <p className="text-xs opacity-70">{t("readOnlyNote")}</p>
        </div>

        {profileError && (
          <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200">
            {profileError}
          </div>
        )}
        {profileSaved && (
          <div role="status" className="rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-100">
            {t("profileSavedMsg")}
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("emailOptionalLabel")}</span>
            <input className="field cursor-not-allowed opacity-70" value={emailDisplay || "—"} readOnly disabled />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("mobileOptionalLabel")}</span>
            <input className="field cursor-not-allowed opacity-70" value={mobileDisplay || "—"} readOnly disabled />
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("fullName")} *</span>
            <input
              className="field"
              maxLength={120}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              required
            />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("preferredLanguageLabel")}</span>
            <select
              className="field"
              value={preferredLanguage}
              onChange={(e) => setPreferredLanguage(e.target.value as Lang)}
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
        </div>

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
              {hasCustomIncome && <option value={incomeRange}>{incomeRange}</option>}
            </select>
          </label>
        </div>

        <button type="submit" disabled={profileBusy} className="btn-primary">
          <Save size={16} />
          {profileBusy ? t("savingProfile") : t("saveProfileButton")}
        </button>
      </form>

      <form className="glass space-y-4 p-6" onSubmit={handleChangePassword} noValidate>
        <h2 className="text-start text-lg font-bold">{t("changePasswordTitle")}</h2>

        {pwError && (
          <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200">
            {pwError}
          </div>
        )}
        {pwSuccess && (
          <div role="status" className="rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-100">
            {t("passwordChangedMsg")}
          </div>
        )}

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("currentPasswordLabel")}</span>
          <div className="relative">
            <input
              className="field pe-11"
              type={showPw ? "text" : "password"}
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
            />
            <button
              type="button"
              onClick={() => setShowPw((v) => !v)}
              aria-label={showPw ? t("hidePassword") : t("showPassword")}
              className="absolute inset-y-0 end-2 flex items-center px-1.5 text-slate-500 hover:text-ink dark:text-slate-300 dark:hover:text-white"
            >
              {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </label>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("newPasswordLabel")}</span>
            <input
              className="field"
              type={showPw ? "text" : "password"}
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              required
            />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("confirmPasswordLabel")}</span>
            <input
              className="field"
              type={showPw ? "text" : "password"}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
          </label>
        </div>
        <p className="text-start text-xs opacity-70">{t("passwordGuidance")}</p>

        <button type="submit" disabled={pwBusy} className="btn-ghost">
          <KeyRound size={16} />
          {pwBusy ? t("changingPassword") : t("changePasswordButton")}
        </button>
      </form>
    </div>
  );
}

export default function ProfilePage() {
  const { user } = useAuth();
  if (!user) return <GuestProfileWizard />;
  return <AuthenticatedProfile initialUser={user} />;
}
