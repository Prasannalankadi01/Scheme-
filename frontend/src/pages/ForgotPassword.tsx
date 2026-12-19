import { KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { api } from "../services/api";
import { formatAuthError } from "../utils/authHelpers";

export default function ForgotPassword() {
  const { t } = useApp();
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");
  const [devToken, setDevToken] = useState<string | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setSuccessMsg("");
    setDevToken(null);

    if (!identifier.trim()) {
      setError(t("errRequired"));
      return;
    }

    setBusy(true);
    try {
      const res = await api.forgotPassword(identifier.trim());
      setSuccessMsg(t("forgotGenericSuccess"));
      if (res.dev_reset_token) {
        setDevToken(res.dev_reset_token);
      }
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
          <h1 className="text-2xl font-extrabold">{t("forgotTitle")}</h1>
          <p className="text-sm opacity-75">{t("forgotSubtitle")}</p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200"
          >
            {error}
          </div>
        )}

        {successMsg && (
          <div
            role="status"
            className="rounded-xl border border-emerald-300 bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-100"
          >
            {successMsg}
          </div>
        )}

        {devToken && (
          <div className="space-y-2 rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-start text-xs text-amber-950 dark:border-amber-400/40 dark:bg-amber-400/15 dark:text-amber-100">
            <p className="font-bold">{t("devResetBoxTitle")}</p>
            <code className="block break-all rounded bg-white/80 px-2 py-1 font-mono text-xs text-slate-900 dark:bg-navy/80 dark:text-slate-100">
              {devToken}
            </code>
            <Link
              to={`/reset-password?token=${encodeURIComponent(devToken)}`}
              className="btn-ghost !py-1.5 text-xs"
            >
              {t("devResetProceed")}
            </Link>
          </div>
        )}

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("identifierLabel")}</span>
          <input
            className="field"
            type="text"
            placeholder={t("identifierPlaceholder")}
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            required
          />
        </label>

        <button type="submit" disabled={busy} className="btn-primary w-full">
          <KeyRound size={16} />
          {busy ? t("sendingReset") : t("sendResetButton")}
        </button>

        <div className="text-center text-sm">
          <Link to="/login" className="font-medium text-saffron underline">
            {t("backToLogin")}
          </Link>
        </div>
      </form>
    </div>
  );
}
