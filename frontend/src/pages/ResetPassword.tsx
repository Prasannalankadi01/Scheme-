import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import { evaluatePassword, formatAuthError } from "../utils/authHelpers";

export default function ResetPassword() {
  const { t } = useApp();
  const [params] = useSearchParams();

  const [token, setToken] = useState(() => params.get("token") ?? "");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  const pwCheck = evaluatePassword(newPassword);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");

    if (!token.trim()) return setError(t("errRequired"));
    if (pwCheck.tooLong) return setError(t("errPasswordTooLong"));
    if (!pwCheck.valid) return setError(t("errPasswordPolicy"));
    if (newPassword !== confirmPassword) return setError(t("errPasswordMismatch"));

    setBusy(true);
    try {
      await api.resetPassword({
        token: token.trim(),
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setDone(true);
    } catch (err) {
      setError(formatAuthError(err, t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <form className="glass space-y-4 p-6" onSubmit={onSubmit} noValidate>
        <div className="space-y-1 text-start">
          <h1 className="text-2xl font-extrabold">{t("resetTitle")}</h1>
          <p className="text-sm opacity-75">{t("resetSubtitle")}</p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200"
          >
            {error}
          </div>
        )}

        {done ? (
          <div className="space-y-4">
            <div
              role="status"
              className="rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-100"
            >
              {t("resetSuccessMsg")}
            </div>
            <Link to="/login" className="btn-primary w-full">
              {t("backToLogin")}
            </Link>
          </div>
        ) : (
          <>
            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("resetTokenLabel")}</span>
              <input
                className="field font-mono text-sm"
                type="text"
                value={token}
                onChange={(e) => setToken(e.target.value)}
                required
              />
            </label>

            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("newPasswordLabel")}</span>
              <div className="relative">
                <input
                  className="field pe-11"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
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
              <span className="mt-1 block text-xs opacity-70">{t("passwordGuidance")}</span>
            </label>

            <label className="block text-start">
              <span className="mb-1 block text-sm font-medium">{t("confirmPasswordLabel")}</span>
              <input
                className="field"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
            </label>

            <button type="submit" disabled={busy} className="btn-primary w-full">
              <ShieldCheck size={16} />
              {busy ? t("resetting") : t("resetButton")}
            </button>

            <div className="text-center text-sm">
              <Link to="/login" className="font-medium text-saffron underline">
                {t("backToLogin")}
              </Link>
            </div>
          </>
        )}
      </form>
    </div>
  );
}
