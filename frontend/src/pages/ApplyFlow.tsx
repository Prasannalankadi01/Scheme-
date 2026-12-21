import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Circle,
  Download,
  ExternalLink,
  FileText,
  HelpCircle,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, LoadState, Ring, SchemePicker, useSchemeSelection } from "../components/ui";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import type { SavedApplication } from "../types";
import { analyzeEligibility, getSchemeExtraFields } from "../utils/eligibilityHelpers";
import { resolvePortalLinks, resolveSavedPortalLinks } from "../utils/portalLinks";

const STEPS = [
  "stepSelect",
  "stepEligibility",
  "stepForm",
  "stepDocuments",
  "stepReview",
  "stepConfirm",
] as const;

export default function ApplyFlow() {
  const { t, pick, pickLocalized, profile, uploads, setUploads } = useApp();
  const [params, setParams] = useSearchParams();
  const requestedScheme = params.get("scheme");
  const { scheme, result, options, query, setQuery, state, reload } = useSchemeSelection(requestedScheme);

  const [step, setStep] = useState<number>(requestedScheme ? 1 : 0);
  const [form, setForm] = useState<Record<string, string>>({});
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [docError, setDocError] = useState("");
  const [docBusy, setDocBusy] = useState("");
  const [submitBusy, setSubmitBusy] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [savedApp, setSavedApp] = useState<SavedApplication | null>(null);

  // Sync profile defaults into form whenever profile loads or scheme changes (without wiping user edits)
  useEffect(() => {
    setForm((prev) => ({
      full_name: prev.full_name ?? "",
      phone: prev.phone ?? "",
      aadhaar: prev.aadhaar ?? "",
      age: prev.age ?? (profile.age != null ? String(profile.age) : ""),
      state: prev.state ?? (profile.state ?? ""),
      district: prev.district ?? (profile.district ?? ""),
      occupation: prev.occupation ?? (profile.occupation ?? ""),
      annual_income: prev.annual_income ?? (profile.annual_income != null ? String(profile.annual_income) : ""),
      education: prev.education ?? (profile.education ?? ""),
      category: prev.category ?? (profile.category ?? ""),
      gender: prev.gender ?? (profile.gender ?? ""),
      ...prev,
    }));
  }, [profile]);

  const extraFields = useMemo(() => (scheme ? getSchemeExtraFields(scheme) : []), [scheme]);
  const analysis = useMemo(
    () => (scheme ? analyzeEligibility(scheme, profile, result) : { comparisons: [], missingProfileFields: [] }),
    [scheme, profile, result],
  );

  if (state !== "ready" && !scheme) return <LoadState state={state} retry={reload} />;
  if (!scheme) return <p className="glass p-8 text-center">{t("empty")}</p>;

  const effectiveEligibilityStatus =
    scheme.verification_status === "needs_verification"
      ? "needs_verification"
      : (result?.status ?? "needs_verification");

  const portal = resolvePortalLinks(scheme);
  const totalDocs = scheme.documents.length;
  const uploadedCount = scheme.documents.filter((d) => uploads[d.id]).length;
  const docsPercent = totalDocs ? Math.round((uploadedCount / totalDocs) * 100) : 0;

  const setField = (key: string, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFormErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };

  function validateForm(): boolean {
    const errors: Record<string, string> = {};
    const req = (key: string) => {
      if (!(form[key] ?? "").trim()) errors[key] = t("errRequired");
    };
    req("full_name");
    req("state");

    const phone = (form.phone ?? "").replace(/\D/g, "");
    if (!/^[6-9]\d{9}$/.test(phone)) errors.phone = t("errPhone");

    const aadhaar = (form.aadhaar ?? "").replace(/\D/g, "");
    if (!/^\d{12}$/.test(aadhaar)) errors.aadhaar = t("errAadhaar");

    const ageNum = Number(form.age);
    if (!form.age || !Number.isInteger(ageNum) || ageNum < 1 || ageNum > 120) {
      errors.age = t("errAge");
    }

    const incomeNum = Number(form.annual_income);
    if (form.annual_income === "" || Number.isNaN(incomeNum) || incomeNum < 0) {
      errors.annual_income = t("errIncome");
    }

    for (const ef of extraFields) {
      if (ef.required && !(form[ef.key] ?? "").trim()) {
        errors[ef.key] = t("errRequired");
      }
    }

    setFormErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function uploadDoc(id: string, input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    setDocError("");
    setDocBusy(id);
    try {
      await api.validateDocument(file);
      setUploads((all) => ({ ...all, [id]: file.name }));
    } catch (e) {
      setDocError(e instanceof Error ? e.message : t("retry"));
    } finally {
      setDocBusy("");
    }
  }

  async function handleSubmit() {
    if (!scheme || submitBusy) return;
    setSubmitBusy(true);
    setSubmitError("");
    try {
      const uploadedDocs = scheme.documents.map((d) => ({
        id: d.id,
        name: pickLocalized(d, "name"),
        filename: uploads[d.id] ?? null,
      }));
      const cleanForm: Record<string, unknown> = { ...form };
      if (form.age !== "") cleanForm.age = Number(form.age);
      if (form.annual_income !== "") cleanForm.annual_income = Number(form.annual_income);

      const saved = await api.createApplication({
        scheme_id: scheme.id,
        eligibility_status: effectiveEligibilityStatus,
        form_data: cleanForm,
        uploaded_docs: uploadedDocs,
      });
      setSavedApp(saved);
      setStep(5);
      window.scrollTo(0, 0);
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : t("retry"));
    } finally {
      setSubmitBusy(false);
    }
  }

  const maskAadhaar = (raw: string) => {
    const digits = raw.replace(/\D/g, "");
    return digits.length === 12 ? `XXXX-XXXX-${digits.slice(-4)}` : raw;
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">{t("applyFlowTitle")}</h1>
        <Link className="btn-ghost !py-1.5 text-xs" to="/applications">{t("applicationsNav")}</Link>
      </div>

      {/* Step indicator */}
      <nav aria-label="Application steps" className="glass p-3">
        <ol className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
          {STEPS.map((key, idx) => {
            const active = idx === step;
            const done = idx < step;
            const clickable = idx < step && step < 5;
            return (
              <li key={key}>
                <button
                  type="button"
                  disabled={!clickable}
                  onClick={() => clickable && setStep(idx)}
                  className={`flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-xs font-semibold transition ${
                    active
                      ? "bg-saffron text-navy"
                      : done
                        ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                        : "opacity-55"
                  }`}
                >
                  <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full border border-current text-[11px]">
                    {done ? <Check size={12} /> : idx + 1}
                  </span>
                  <span className="truncate">{t(key)}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {/* Step 0: Select scheme */}
      {step === 0 && (
        <motion.section initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="glass p-5 space-y-4">
          <SchemePicker
            scheme={scheme}
            options={options}
            query={query}
            onQuery={setQuery}
            onSelect={(id) => setParams({ scheme: id })}
          />
          <div className="rounded-xl border border-slate-200 p-4 dark:border-white/10 space-y-2">
            <p className="text-xs font-semibold text-saffron">{scheme.level} · {scheme.state}</p>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-bold">{pickLocalized(scheme, "name")}</h2>
              <Badge status={effectiveEligibilityStatus} />
            </div>
            <p className="text-sm opacity-75">{pickLocalized(scheme, "summary")}</p>
            {pickLocalized(scheme, "benefit") && (
              <p className="text-sm"><b>{t("benefit")}:</b> {pickLocalized(scheme, "benefit")}</p>
            )}
          </div>
          <div className="flex justify-end">
            <button type="button" className="btn-primary" onClick={() => setStep(1)}>
              {t("next")} <ArrowRight size={16} />
            </button>
          </div>
        </motion.section>
      )}

      {/* Step 1: Eligibility check */}
      {step === 1 && (
        <motion.section initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="glass p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-saffron">{scheme.level} · {scheme.state}</p>
              <h2 className="text-xl font-bold">{pickLocalized(scheme, "name")}</h2>
            </div>
            <Badge status={effectiveEligibilityStatus} />
          </div>

          {effectiveEligibilityStatus === "needs_verification" && (
            <p className="flex gap-2 rounded-xl bg-amber-400/15 p-3 text-sm">
              <AlertTriangle size={18} className="shrink-0 text-amber-500" />
              <span>{t("needsVerificationProceed")}</span>
            </p>
          )}

          <h3 className="font-bold">{t("eligibilityCheckTitle")}</h3>
          {analysis.comparisons.length > 0 ? (
            <ul className="space-y-2 text-sm">
              {analysis.comparisons.map((c) => (
                <li key={c.id} className="flex gap-2 rounded-xl border border-slate-200 p-3 dark:border-white/10">
                  {c.outcome === "match" ? (
                    <Check size={18} className="shrink-0 text-emerald-brand" />
                  ) : c.outcome === "mismatch" ? (
                    <X size={18} className="shrink-0 text-rose-500" />
                  ) : (
                    <HelpCircle size={18} className="shrink-0 text-amber-500" />
                  )}
                  <div>
                    <p className="font-semibold">{pick({ label: c.labelEn, label_te: c.labelTe }, "label")}</p>
                    <p className="text-xs opacity-70">{pick({ detail: c.detailEn, detail_te: c.detailTe }, "detail")}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm opacity-75">{t("noRulesListed")}</p>
          )}

          {scheme.source_meta?.eligibility_text && (
            <div className="rounded-xl bg-slate-200/60 p-3 text-xs whitespace-pre-line dark:bg-white/5">
              {scheme.source_meta.eligibility_text}
            </div>
          )}

          {analysis.missingProfileFields.length > 0 && (
            <div className="rounded-xl border border-amber-400/40 bg-amber-400/10 p-3 text-sm space-y-2">
              <p className="font-semibold">{t("missingProfileTitle")}</p>
              <p className="text-xs opacity-80">
                {analysis.missingProfileFields.map((f) => pick({ label: f.labelEn, label_te: f.labelTe }, "label")).join(", ")}
              </p>
              <Link className="btn-ghost !py-1.5 text-xs" to="/profile">
                {t("updateProfileLink")}
              </Link>
            </div>
          )}

          <div className="flex justify-between gap-3 pt-2">
            <button type="button" className="btn-ghost" onClick={() => setStep(0)}>
              <ArrowLeft size={16} /> {t("back")}
            </button>
            <button type="button" className="btn-primary" onClick={() => setStep(2)}>
              {t("next")} <ArrowRight size={16} />
            </button>
          </div>
        </motion.section>
      )}

      {/* Step 2: Application form */}
      {step === 2 && (
        <motion.form
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="glass p-5 space-y-4"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (validateForm()) setStep(3);
          }}
        >
          <h2 className="text-xl font-bold">{t("stepForm")}</h2>

          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("fullName")} *</span>
              <input className="field" value={form.full_name ?? ""} onChange={(e) => setField("full_name", e.target.value)} />
              {formErrors.full_name && <span className="text-xs text-rose-500">{formErrors.full_name}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("phoneNumber")} *</span>
              <input className="field" inputMode="tel" maxLength={15} value={form.phone ?? ""} onChange={(e) => setField("phone", e.target.value)} />
              {formErrors.phone && <span className="text-xs text-rose-500">{formErrors.phone}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("aadhaarNumber")} *</span>
              <input className="field" inputMode="numeric" maxLength={14} value={form.aadhaar ?? ""} onChange={(e) => setField("aadhaar", e.target.value)} />
              {formErrors.aadhaar && <span className="text-xs text-rose-500">{formErrors.aadhaar}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("age")} *</span>
              <input className="field" type="number" min={1} max={120} value={form.age ?? ""} onChange={(e) => setField("age", e.target.value)} />
              {formErrors.age && <span className="text-xs text-rose-500">{formErrors.age}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("state")} *</span>
              <input className="field" value={form.state ?? ""} onChange={(e) => setField("state", e.target.value)} />
              {formErrors.state && <span className="text-xs text-rose-500">{formErrors.state}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("district")}</span>
              <input className="field" value={form.district ?? ""} onChange={(e) => setField("district", e.target.value)} />
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("income")} *</span>
              <input className="field" type="number" min={0} value={form.annual_income ?? ""} onChange={(e) => setField("annual_income", e.target.value)} />
              {formErrors.annual_income && <span className="text-xs text-rose-500">{formErrors.annual_income}</span>}
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("occupation")}</span>
              <input className="field" value={form.occupation ?? ""} onChange={(e) => setField("occupation", e.target.value)} />
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("gender")}</span>
              <input className="field" value={form.gender ?? ""} onChange={(e) => setField("gender", e.target.value)} />
            </label>

            <label className="block">
              <span className="mb-1 block text-sm font-medium">{t("category")}</span>
              <input className="field" value={form.category ?? ""} onChange={(e) => setField("category", e.target.value)} />
            </label>

            <label className="block sm:col-span-2">
              <span className="mb-1 block text-sm font-medium">{t("education")}</span>
              <input className="field" value={form.education ?? ""} onChange={(e) => setField("education", e.target.value)} />
            </label>

            {extraFields.map((ef) => (
              <label key={ef.key} className="block">
                <span className="mb-1 block text-sm font-medium">
                  {pick({ label: ef.labelEn, label_te: ef.labelTe }, "label")}{ef.required ? " *" : ""}
                </span>
                {ef.type === "select" ? (
                  <select className="field" value={form[ef.key] ?? ""} onChange={(e) => setField(ef.key, e.target.value)}>
                    <option value="">{t("select")}</option>
                    {ef.options?.map((o) => (
                      <option key={o.value} value={o.value}>{pick({ label: o.en, label_te: o.te }, "label")}</option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="field"
                    type={ef.type}
                    min={ef.type === "number" ? 0 : undefined}
                    step={ef.type === "number" ? "any" : undefined}
                    value={form[ef.key] ?? ""}
                    onChange={(e) => setField(ef.key, e.target.value)}
                  />
                )}
                {formErrors[ef.key] && <span className="text-xs text-rose-500">{formErrors[ef.key]}</span>}
              </label>
            ))}
          </div>

          <div className="flex justify-between gap-3 pt-2">
            <button type="button" className="btn-ghost" onClick={() => setStep(1)}>
              <ArrowLeft size={16} /> {t("back")}
            </button>
            <button type="submit" className="btn-primary">
              {t("next")} <ArrowRight size={16} />
            </button>
          </div>
        </motion.form>
      )}

      {/* Step 3: Documents */}
      {step === 3 && (
        <motion.section initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="glass p-5 space-y-4">
          <div className="flex items-center gap-4">
            <Ring percent={docsPercent} size={80} label={`${docsPercent}%`} />
            <div>
              <h2 className="text-xl font-bold">{t("checklist")}</h2>
              <p className="text-sm opacity-75">
                {t("docsProgress")}: {uploadedCount} / {totalDocs}
              </p>
            </div>
          </div>

          {docError && <p role="alert" className="text-sm text-rose-500">{docError}</p>}

          {totalDocs === 0 ? (
            <p className="rounded-xl bg-amber-400/15 p-4 text-sm">{t("noDocsListed")}</p>
          ) : (
            <>
              <ul className="divide-y divide-slate-200 dark:divide-white/10">
                {scheme.documents.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center gap-3 py-3">
                    {uploads[d.id] ? <CheckCircle2 className="text-emerald-brand" /> : <Circle className="opacity-30" />}
                    <div className="mr-auto min-w-0">
                      <p className="font-semibold">{pickLocalized(d, "name")}</p>
                      <p className="truncate text-xs opacity-60">
                        {uploads[d.id] ? `${uploads[d.id]} · ${t("provided")}` : t("missing")}
                      </p>
                    </div>
                    {uploads[d.id] ? (
                      <button
                        type="button"
                        className="btn-ghost text-sm"
                        onClick={() => setUploads((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== d.id)))}
                      >
                        {t("remove")}
                      </button>
                    ) : (
                      <label className="btn-ghost text-sm focus-within:outline-2 focus-within:outline-saffron">
                        <Upload size={15} /> {docBusy === d.id ? "…" : t("upload")}
                        <input
                          type="file"
                          accept="application/pdf"
                          className="sr-only"
                          disabled={!!docBusy}
                          onChange={(e) => uploadDoc(d.id, e.target)}
                        />
                      </label>
                    )}
                  </li>
                ))}
              </ul>
              {uploadedCount < totalDocs && (
                <p className="flex gap-2 rounded-xl bg-amber-400/15 p-3 text-sm">
                  <AlertTriangle size={18} className="shrink-0 text-amber-500" />
                  <span>{t("missingDocsWarning")}</span>
                </p>
              )}
            </>
          )}

          <p className="text-xs opacity-60">{t("privacy")}</p>
          <div className="flex justify-between gap-3 pt-2">
            <button type="button" className="btn-ghost" onClick={() => setStep(2)}>
              <ArrowLeft size={16} /> {t("back")}
            </button>
            <button type="button" className="btn-primary" onClick={() => setStep(4)}>
              {t("next")} <ArrowRight size={16} />
            </button>
          </div>
        </motion.section>
      )}

      {/* Step 4: Review & Submit */}
      {step === 4 && (
        <motion.section initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="glass p-5 space-y-4">
          <h2 className="text-xl font-bold">{t("reviewTitle")}</h2>

          <div className="rounded-xl border border-slate-200 p-4 dark:border-white/10 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-bold">{pickLocalized(scheme, "name")}</p>
              <Badge status={effectiveEligibilityStatus} />
            </div>
            <p className="text-xs opacity-70">{scheme.level} · {scheme.state}</p>
          </div>

          <dl className="divide-y divide-slate-200 text-sm dark:divide-white/10">
            {Object.entries(form)
              .filter(([, val]) => String(val ?? "").trim() !== "")
              .map(([key, val]) => (
                <div key={key} className="flex justify-between gap-4 py-2">
                  <dt className="capitalize opacity-65">{key.replace(/_/g, " ")}</dt>
                  <dd className="font-semibold text-right">
                    {key === "aadhaar" ? maskAadhaar(String(val)) : String(val)}
                  </dd>
                </div>
              ))}
          </dl>

          <p className="flex items-center gap-2 text-sm">
            <FileText size={16} /> {t("docsProgress")}: <b>{uploadedCount} / {totalDocs}</b>
          </p>

          <p className="flex gap-2 rounded-xl bg-amber-400/15 p-3 text-sm">
            <AlertTriangle size={18} className="shrink-0 text-amber-500" />
            <span>{t("savedNote")}</span>
          </p>

          {submitError && <p role="alert" className="text-sm text-rose-500">{submitError}</p>}

          <div className="flex flex-wrap justify-between gap-3 pt-2">
            <button type="button" className="btn-ghost" onClick={() => setStep(3)}>
              <ArrowLeft size={16} /> {t("back")}
            </button>
            <button type="button" className="btn-primary" disabled={submitBusy} onClick={handleSubmit}>
              {submitBusy ? t("submitting") : t("submitApplication")}
            </button>
          </div>
        </motion.section>
      )}

      {/* Step 5: Confirmation */}
      {step === 5 && savedApp && (() => {
        const savedLinks = resolveSavedPortalLinks(savedApp.official_apply_url, savedApp.myscheme_url);
        const primaryUrl = savedLinks.applyUrl ?? savedLinks.myschemeUrl ?? portal.applyUrl ?? portal.myschemeUrl;
        const secondaryUrl = savedLinks.applyUrl ? savedLinks.myschemeUrl : null;
        return (
          <motion.section initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="glass p-6 space-y-5">
            <div className="flex items-center gap-3">
              <CheckCircle2 size={32} className="text-emerald-brand shrink-0" />
              <div>
                <h2 className="text-2xl font-bold">{t("confirmationTitle")}</h2>
                <p className="text-sm opacity-75">
                  {t("applicationIdLabel")}: <b className="text-saffron">{savedApp.application_id}</b>
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 p-4 dark:border-white/10 space-y-2 text-sm">
              <p><b>{savedApp.scheme_name}</b> ({savedApp.scheme_level} · {savedApp.scheme_state})</p>
              <p>{t("fullName")}: <b>{savedApp.applicant_name}</b></p>
              <p>{t("statusLabel")}: <b>{savedApp.status}</b></p>
            </div>

            {savedLinks.needsMyschemeHop && (
              <p className="rounded-xl bg-slate-200/60 p-3 text-sm dark:bg-white/10">
                {t("myschemeHopStep")}
              </p>
            )}

            <p className="flex gap-2 rounded-xl bg-amber-400/15 p-3 text-sm">
              <AlertTriangle size={18} className="shrink-0 text-amber-500" />
              <span>{t("finalPortalNote")} {t("savedNote")}</span>
            </p>

            <div className="flex flex-wrap gap-3">
              <a
                className="btn-ghost"
                href={api.applicationPdfUrl(savedApp.application_id)}
                download={`${savedApp.application_id}.pdf`}
              >
                <Download size={16} /> {t("downloadPdf")}
              </a>

              {primaryUrl && (
                <a
                  className="btn-primary"
                  href={primaryUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {savedLinks.applyUrl ? t("applyOnPortal") : t("viewOnMyschemeApply")} <ExternalLink size={16} />
                </a>
              )}

              {secondaryUrl && (
                <a
                  className="btn-ghost"
                  href={secondaryUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {t("viewSchemeDetails")} <ExternalLink size={14} />
                </a>
              )}
            </div>

            <div>
              <Link className="text-sm font-semibold text-saffron underline" to="/applications">
                {t("applicationsNav")} →
              </Link>
            </div>
          </motion.section>
        );
      })()}
    </div>
  );
}
