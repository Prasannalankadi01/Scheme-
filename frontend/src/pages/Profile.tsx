import { Eye, EyeOff, KeyRound, Save } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { readProfileExtras, saveProfileExtras, useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import { LANGUAGES } from "../languages";
import { api } from "../services/api";
import type { AuthUser, Lang, Profile } from "../types";
import {
  evaluatePassword,
  formatAuthError,
  GENDER_OPTIONS,
  INCOME_RANGES,
  STATES_28_LIST,
  UTS_8_LIST,
} from "../utils/authHelpers";

// [value, English, Telugu]
type Option = [string, string, string];

const OCCUPATIONS: Option[] = [
  ["farmer", "Farmer", "రైతు"],
  ["student", "Student", "విద్యార్థి"],
  ["fisherman", "Fisherman", "మత్స్యకారుడు"],
  ["weaver", "Weaver", "నేతన్న"],
  ["daily_wage", "Daily wage worker", "దినసరి కూలీ"],
  ["self_employed", "Self-employed", "స్వయం ఉపాధి"],
  ["unemployed", "Unemployed", "నిరుద్యోగి"],
  ["senior_citizen", "Senior citizen", "సీనియర్ సిటిజన్"],
  ["other", "Other", "ఇతర"],
];

const CATEGORIES: Option[] = [
  ["General", "General", "జనరల్"],
  ["OBC", "BC / OBC", "బీసీ / OBC"],
  ["SC", "SC", "ఎస్సీ"],
  ["ST", "ST", "ఎస్టీ"],
  ["EWS", "EWS", "EWS"],
];

const INSTITUTION_TYPES: Option[] = [
  ["government", "Government", "ప్రభుత్వం"],
  ["private", "Private", "ప్రైవేట్"],
  ["aided", "Aided", "ఎయిడెడ్"],
];

function OccupationExtraFields({
  occupation,
  isTe,
  values,
  onChange,
}: {
  occupation: string;
  isTe: boolean;
  values: {
    landOwnedAcres: string;
    tenantFarmer: string;
    studentClass: string;
    institutionType: string;
    lastExamPct: string;
    fisheriesRegistered: string;
    ownsBoat: string;
  };
  onChange: (patch: Partial<typeof values>) => void;
}) {
  const occ = occupation.toLowerCase();

  if (occ === "farmer") {
    return (
      <div className="grid gap-4 rounded-xl border border-saffron/35 bg-saffron/5 p-4 sm:grid-cols-2">
        <p className="sm:col-span-2 text-xs font-bold uppercase tracking-wide text-saffron">
          {isTe ? "రైతు వివరాలు" : "Farmer details"}
        </p>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "సొంత భూమి (ఎకరాలు)" : "Land owned (acres)"}
          </span>
          <input
            className="field"
            type="number"
            min={0}
            step="any"
            value={values.landOwnedAcres}
            onChange={(e) => onChange({ landOwnedAcres: e.target.value })}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "కౌలు రైతా?" : "Tenant farmer?"}
          </span>
          <select
            className="field"
            value={values.tenantFarmer}
            onChange={(e) => onChange({ tenantFarmer: e.target.value })}
          >
            <option value="">{isTe ? "ఎంచుకోండి" : "Select"}</option>
            <option value="yes">{isTe ? "అవును" : "Yes"}</option>
            <option value="no">{isTe ? "కాదు" : "No"}</option>
          </select>
        </label>
      </div>
    );
  }

  if (occ === "student") {
    return (
      <div className="grid gap-4 rounded-xl border border-saffron/35 bg-saffron/5 p-4 sm:grid-cols-3">
        <p className="sm:col-span-3 text-xs font-bold uppercase tracking-wide text-saffron">
          {isTe ? "విద్యార్థి వివరాలు" : "Student details"}
        </p>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "తరగతి / కోర్సు" : "Class / Course"}
          </span>
          <input
            className="field"
            type="text"
            placeholder={isTe ? "ఉదా: B.Tech / 10వ తరగతి" : "e.g., B.Tech / Class 10"}
            value={values.studentClass}
            onChange={(e) => onChange({ studentClass: e.target.value })}
          />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "సంస్థ రకం" : "Institution type"}
          </span>
          <select
            className="field"
            value={values.institutionType}
            onChange={(e) => onChange({ institutionType: e.target.value })}
          >
            <option value="">{isTe ? "ఎంచుకోండి" : "Select"}</option>
            {INSTITUTION_TYPES.map(([val, en, te]) => (
              <option key={val} value={val}>
                {isTe ? te : en}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "గత పరీక్ష శాతం (%)" : "Last exam percentage (%)"}
          </span>
          <input
            className="field"
            type="number"
            min={0}
            max={100}
            step="any"
            value={values.lastExamPct}
            onChange={(e) => onChange({ lastExamPct: e.target.value })}
          />
        </label>
      </div>
    );
  }

  if (occ === "fisherman") {
    return (
      <div className="grid gap-4 rounded-xl border border-saffron/35 bg-saffron/5 p-4 sm:grid-cols-2">
        <p className="sm:col-span-2 text-xs font-bold uppercase tracking-wide text-saffron">
          {isTe ? "మత్స్యకారుడి వివరాలు" : "Fisherman details"}
        </p>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "మత్స్య సహకార సంఘంలో నమోదు అయిందా?" : "Registered with fisheries society?"}
          </span>
          <select
            className="field"
            value={values.fisheriesRegistered}
            onChange={(e) => onChange({ fisheriesRegistered: e.target.value })}
          >
            <option value="">{isTe ? "ఎంచుకోండి" : "Select"}</option>
            <option value="yes">{isTe ? "అవును" : "Yes"}</option>
            <option value="no">{isTe ? "కాదు" : "No"}</option>
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">
            {isTe ? "సొంత పడవ ఉందా?" : "Owns a boat?"}
          </span>
          <select
            className="field"
            value={values.ownsBoat}
            onChange={(e) => onChange({ ownsBoat: e.target.value })}
          >
            <option value="">{isTe ? "ఎంచుకోండి" : "Select"}</option>
            <option value="yes">{isTe ? "అవును" : "Yes"}</option>
            <option value="no">{isTe ? "కాదు" : "No"}</option>
          </select>
        </label>
      </div>
    );
  }

  return null;
}

function GuestProfileForm() {
  const { t, lang, pick, profile, setProfile, consent, setConsent } = useApp();
  const navigate = useNavigate();
  const isTe = lang === "te";

  const [age, setAge] = useState(profile.age != null ? String(profile.age) : "");
  const [gender, setGender] = useState(profile.gender ?? "");
  const [stateVal, setStateVal] = useState(profile.state ?? "");
  const [district, setDistrict] = useState(profile.district ?? "");
  const [occupation, setOccupation] = useState(profile.occupation ?? "");
  const [annualIncome, setAnnualIncome] = useState(
    profile.annual_income != null ? String(profile.annual_income) : "",
  );
  const initialExtras = readProfileExtras(null);
  const [category, setCategory] = useState(initialExtras.category ?? profile.category ?? "");
  const [disabilityStatus, setDisabilityStatus] = useState<string>(
    initialExtras.disability_status ?? profile.disability_status ?? "",
  );
  const [extras, setExtras] = useState({
    landOwnedAcres:
      (initialExtras.land_owned_acres ?? profile.land_owned_acres) != null
        ? String(initialExtras.land_owned_acres ?? profile.land_owned_acres)
        : "",
    tenantFarmer: initialExtras.tenant_farmer ?? profile.tenant_farmer ?? "",
    studentClass: initialExtras.student_class ?? profile.student_class ?? "",
    institutionType: initialExtras.institution_type ?? profile.institution_type ?? "",
    lastExamPct:
      (initialExtras.last_exam_percentage ?? profile.last_exam_percentage) != null
        ? String(initialExtras.last_exam_percentage ?? profile.last_exam_percentage)
        : "",
    fisheriesRegistered:
      initialExtras.fisheries_society_registered ?? profile.fisheries_society_registered ?? "",
    ownsBoat: initialExtras.owns_boat ?? profile.owns_boat ?? "",
  });
  const [error, setError] = useState("");

  function handleSave(e: FormEvent) {
    e.preventDefault();
    setError("");
    const ageNum = age.trim() ? Number(age) : null;
    if (ageNum !== null && (!Number.isInteger(ageNum) || ageNum < 1 || ageNum > 120)) {
      return setError(t("errAge"));
    }
    const incomeNum = annualIncome.trim() ? Number(annualIncome) : null;
    if (incomeNum !== null && (Number.isNaN(incomeNum) || incomeNum < 0)) {
      return setError(t("errIncome"));
    }
    if (!stateVal) {
      return setError(isTe ? "దయచేసి రాష్ట్రాన్ని ఎంచుకోండి." : "Please select your State / UT.");
    }

    const updated: Profile = {
      ...profile,
      age: ageNum,
      gender: gender || null,
      state: stateVal || null,
      district: district.trim() || null,
      occupation: occupation || null,
      annual_income: incomeNum,
      category: category || null,
      disability_status: (disabilityStatus as Profile["disability_status"]) || null,
      land_owned_acres: extras.landOwnedAcres.trim() ? Number(extras.landOwnedAcres) : null,
      tenant_farmer: (extras.tenantFarmer as Profile["tenant_farmer"]) || null,
      student_class: extras.studentClass.trim() || null,
      institution_type: (extras.institutionType as Profile["institution_type"]) || null,
      last_exam_percentage: extras.lastExamPct.trim() ? Number(extras.lastExamPct) : null,
      fisheries_society_registered:
        (extras.fisheriesRegistered as Profile["fisheries_society_registered"]) || null,
      owns_boat: (extras.ownsBoat as Profile["owns_boat"]) || null,
    };

    saveProfileExtras({
      category: updated.category,
      disability_status: updated.disability_status,
      land_owned_acres: updated.land_owned_acres,
      tenant_farmer: updated.tenant_farmer,
      student_class: updated.student_class,
      institution_type: updated.institution_type,
      last_exam_percentage: updated.last_exam_percentage,
      fisheries_society_registered: updated.fisheries_society_registered,
      owns_boat: updated.owns_boat,
      needs: updated.needs,
    }, null);
    try {
      localStorage.setItem("profile", JSON.stringify(updated));
    } catch {
      /* ignore */
    }
    setConsent(true);
    setProfile(updated);
    navigate("/schemes");
  }

  return (
    <form className="glass mx-auto max-w-2xl space-y-4 p-6" onSubmit={handleSave} noValidate>
      <div>
        <h1 className="text-2xl font-extrabold">{t("profile")}</h1>
        <p className="text-sm opacity-75">
          {isTe
            ? "మీ వివరాలను నమోదు చేయండి. మీకు అర్హత ఉన్న పథకాలు స్వయంచాలకంగా చూపబడతాయి."
            : "Fill in your details to see schemes matching your profile automatically."}
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("age")}</span>
          <input className="field" type="number" min={1} max={120} value={age} onChange={(e) => setAge(e.target.value)} />
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("gender")}</span>
          <select className="field" value={gender} onChange={(e) => setGender(e.target.value)}>
            <option value="">{t("select")}</option>
            {GENDER_OPTIONS.map(([val, en]) => (
              <option key={val} value={val}>{pick({ label: en }, "label")}</option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("state")} *</span>
          <select className="field" value={stateVal} onChange={(e) => setStateVal(e.target.value)}>
            <option value="">{t("select")}</option>
            <optgroup label="States (28)">
              {STATES_28_LIST.map((s) => <option key={s} value={s}>{pick({ label: s }, "label")}</option>)}
            </optgroup>
            <optgroup label="Union Territories (8)">
              {UTS_8_LIST.map((s) => <option key={s} value={s}>{pick({ label: s }, "label")}</option>)}
            </optgroup>
          </select>
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("district")}</span>
          <input className="field" maxLength={60} value={district} onChange={(e) => setDistrict(e.target.value)} />
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("occupation")}</span>
          <select className="field" value={occupation} onChange={(e) => setOccupation(e.target.value)}>
            <option value="">{t("select")}</option>
            {OCCUPATIONS.map(([val, en, te]) => (
              <option key={val} value={val}>{isTe ? te : en}</option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t("income")}</span>
          <input className="field" type="number" min={0} value={annualIncome} onChange={(e) => setAnnualIncome(e.target.value)} />
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{isTe ? "సామాజిక వర్గం" : "Social category"}</span>
          <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">{t("select")}</option>
            {CATEGORIES.map(([val, en, te]) => (
              <option key={val} value={val}>{isTe ? te : en}</option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="mb-1 block text-sm font-medium">{isTe ? "దివ్యాంగ స్థితి" : "Disability status"}</span>
          <select className="field" value={disabilityStatus} onChange={(e) => setDisabilityStatus(e.target.value)}>
            <option value="">{t("select")}</option>
            <option value="no">{isTe ? "కాదు (No)" : "No"}</option>
            <option value="yes">{isTe ? "అవును (Yes)" : "Yes"}</option>
          </select>
        </label>
      </div>

      <OccupationExtraFields
        occupation={occupation}
        isTe={isTe}
        values={extras}
        onChange={(patch) => setExtras((prev) => ({ ...prev, ...patch }))}
      />

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        {t("consent")}
      </label>

      <button type="submit" className="btn-primary">
        <Save size={16} /> {t("save")}
      </button>
    </form>
  );
}

function AuthenticatedProfile({ initialUser }: { initialUser: AuthUser }) {
  const { t, lang, pick, profile, setProfile } = useApp();
  const { updateUserProfile } = useAuth();
  const navigate = useNavigate();
  const isTe = lang === "te";

  const [fullName, setFullName] = useState(initialUser.full_name);
  const [preferredLanguage, setPreferredLanguage] = useState<Lang>(initialUser.preferred_language);
  const [age, setAge] = useState(initialUser.age != null ? String(initialUser.age) : "");
  const [gender, setGender] = useState(initialUser.gender ?? "");
  const [stateVal, setStateVal] = useState(initialUser.state ?? "");
  const [district, setDistrict] = useState(initialUser.district ?? "");
  const [occupation, setOccupation] = useState(initialUser.occupation_category ?? "");
  const [incomeRange, setIncomeRange] = useState(initialUser.annual_income_range ?? "");
  const initialExtras = readProfileExtras(initialUser.id);
  const [category, setCategory] = useState(initialExtras.category ?? profile.category ?? "");
  const [disabilityStatus, setDisabilityStatus] = useState<string>(
    initialExtras.disability_status ?? profile.disability_status ?? "",
  );
  const [extras, setExtras] = useState({
    landOwnedAcres:
      (initialExtras.land_owned_acres ?? profile.land_owned_acres) != null
        ? String(initialExtras.land_owned_acres ?? profile.land_owned_acres)
        : "",
    tenantFarmer: initialExtras.tenant_farmer ?? profile.tenant_farmer ?? "",
    studentClass: initialExtras.student_class ?? profile.student_class ?? "",
    institutionType: initialExtras.institution_type ?? profile.institution_type ?? "",
    lastExamPct:
      (initialExtras.last_exam_percentage ?? profile.last_exam_percentage) != null
        ? String(initialExtras.last_exam_percentage ?? profile.last_exam_percentage)
        : "",
    fisheriesRegistered:
      initialExtras.fisheries_society_registered ?? profile.fisheries_society_registered ?? "",
    ownsBoat: initialExtras.owns_boat ?? profile.owns_boat ?? "",
  });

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
        const freshExtras = readProfileExtras(fresh.id);
        setCategory(freshExtras.category ?? "");
        setDisabilityStatus(freshExtras.disability_status ?? "");
        setExtras({
          landOwnedAcres: freshExtras.land_owned_acres != null ? String(freshExtras.land_owned_acres) : "",
          tenantFarmer: freshExtras.tenant_farmer ?? "",
          studentClass: freshExtras.student_class ?? "",
          institutionType: freshExtras.institution_type ?? "",
          lastExamPct: freshExtras.last_exam_percentage != null ? String(freshExtras.last_exam_percentage) : "",
          fisheriesRegistered: freshExtras.fisheries_society_registered ?? "",
          ownsBoat: freshExtras.owns_boat ?? "",
        });
      })
      .catch(() => {
        /* Fallback to AuthContext user state already loaded */
      });
    return () => {
      active = false;
    };
  }, [initialUser.id]);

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

    const extraPatch: Partial<Profile> = {
      category: category || null,
      disability_status: (disabilityStatus as Profile["disability_status"]) || null,
      land_owned_acres: extras.landOwnedAcres.trim() ? Number(extras.landOwnedAcres) : null,
      tenant_farmer: (extras.tenantFarmer as Profile["tenant_farmer"]) || null,
      student_class: extras.studentClass.trim() || null,
      institution_type: (extras.institutionType as Profile["institution_type"]) || null,
      last_exam_percentage: extras.lastExamPct.trim() ? Number(extras.lastExamPct) : null,
      fisheries_society_registered:
        (extras.fisheriesRegistered as Profile["fisheries_society_registered"]) || null,
      owns_boat: (extras.ownsBoat as Profile["owns_boat"]) || null,
    };

    setProfileBusy(true);
    try {
      saveProfileExtras(extraPatch, initialUser.id);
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
      setProfile({ ...profile, ...extraPatch });
      setProfileSaved(true);
      navigate("/schemes");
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
          <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-100">
            <span>{t("profileSavedMsg")}</span>
            <button
              type="button"
              onClick={() => navigate("/schemes")}
              className="font-bold underline"
            >
              {isTe ? "అర్హమైన పథకాలను చూడండి →" : "See eligible schemes →"}
            </button>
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
            <input className="field" maxLength={120} value={fullName} onChange={(e) => setFullName(e.target.value)} required />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("preferredLanguageLabel")}</span>
            <select className="field" value={preferredLanguage} onChange={(e) => setPreferredLanguage(e.target.value as Lang)}>
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>{l.name}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("age")}</span>
            <input className="field" type="number" min={1} max={120} value={age} onChange={(e) => setAge(e.target.value)} />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("gender")}</span>
            <select className="field" value={gender} onChange={(e) => setGender(e.target.value)}>
              <option value="">{t("select")}</option>
              {GENDER_OPTIONS.map(([val, en]) => (
                <option key={val} value={val}>{pick({ label: en }, "label")}</option>
              ))}
            </select>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("state")}</span>
            <select className="field" value={stateVal} onChange={(e) => setStateVal(e.target.value)}>
              <option value="">{t("select")}</option>
              <optgroup label="States (28)">
                {STATES_28_LIST.map((s) => (
                  <option key={s} value={s}>{pick({ label: s }, "label")}</option>
                ))}
              </optgroup>
              <optgroup label="Union Territories (8)">
                {UTS_8_LIST.map((s) => (
                  <option key={s} value={s}>{pick({ label: s }, "label")}</option>
                ))}
              </optgroup>
            </select>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("district")}</span>
            <input className="field" maxLength={60} value={district} onChange={(e) => setDistrict(e.target.value)} />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("occupation")}</span>
            <select className="field" value={occupation} onChange={(e) => setOccupation(e.target.value)}>
              <option value="">{t("select")}</option>
              {OCCUPATIONS.map(([val, en, te]) => (
                <option key={val} value={val}>{isTe ? te : en}</option>
              ))}
            </select>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("annualIncomeRangeLabel")}</span>
            <select className="field" value={incomeRange} onChange={(e) => setIncomeRange(e.target.value)}>
              <option value="">{t("select")}</option>
              {INCOME_RANGES.map(([val, key]) => (
                <option key={val} value={val}>{t(key)}</option>
              ))}
              {hasCustomIncome && <option value={incomeRange}>{incomeRange}</option>}
            </select>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{isTe ? "సామాజిక వర్గం" : "Social category"}</span>
            <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">{t("select")}</option>
              {CATEGORIES.map(([val, en, te]) => (
                <option key={val} value={val}>{isTe ? te : en}</option>
              ))}
            </select>
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{isTe ? "దివ్యాంగ స్థితి" : "Disability status"}</span>
            <select className="field" value={disabilityStatus} onChange={(e) => setDisabilityStatus(e.target.value)}>
              <option value="">{t("select")}</option>
              <option value="no">{isTe ? "కాదు (No)" : "No"}</option>
              <option value="yes">{isTe ? "అవును (Yes)" : "Yes"}</option>
            </select>
          </label>
        </div>

        <OccupationExtraFields
          occupation={occupation}
          isTe={isTe}
          values={extras}
          onChange={(patch) => setExtras((prev) => ({ ...prev, ...patch }))}
        />

        <div className="flex flex-wrap gap-3">
          <button type="submit" disabled={profileBusy} className="btn-primary">
            <Save size={16} />
            {profileBusy ? t("savingProfile") : t("saveProfileButton")}
          </button>
          <button type="button" className="btn-ghost" onClick={() => navigate("/schemes")}>
            {isTe ? "అర్హమైన పథకాలను చూడండి" : "View matching schemes"}
          </button>
        </div>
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
            <input className="field" type={showPw ? "text" : "password"} autoComplete="new-password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
          </label>
          <label className="block text-start">
            <span className="mb-1 block text-sm font-medium">{t("confirmPasswordLabel")}</span>
            <input className="field" type={showPw ? "text" : "password"} autoComplete="new-password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} required />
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
  if (!user) return <GuestProfileForm />;
  return <AuthenticatedProfile initialUser={user} />;
}
