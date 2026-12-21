import { Eye, EyeOff, LogIn } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";
import { formatAuthError } from "../utils/authHelpers";

export default function Login() {
  const { t } = useApp();
  const { login, sessionExpired, clearSessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const from = (location.state as { from?: { pathname?: string; search?: string } } | null)?.from;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    clearSessionExpired();
    if (!identifier.trim() || !password) {
      setError(t("errRequired"));
      return;
    }
    setBusy(true);
    try {
      const signedIn = await login({ identifier: identifier.trim(), password, remember_me: rememberMe });
      if (from?.pathname) {
        navigate(`${from.pathname}${from.search ?? ""}`, { replace: true });
      } else {
        const profileComplete = Boolean(
          signedIn.state && signedIn.age != null && signedIn.occupation_category,
        );
        navigate(profileComplete ? "/schemes" : "/profile", { replace: true });
      }
    } catch (err) {
      setError(formatAuthError(err, t, "login"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md space-y-4">
      <form className="glass space-y-4 p-6" onSubmit={onSubmit} noValidate>
        <div className="space-y-1 text-start">
          <h1 className="text-2xl font-extrabold">{t("loginTitle")}</h1>
          <p className="text-sm opacity-75">{t("loginSubtitle")}</p>
        </div>

        {sessionExpired && !error && (
          <div
            role="status"
            className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900 dark:border-amber-400/30 dark:bg-amber-400/15 dark:text-amber-100"
          >
            {t("sessionExpiredNotice")}
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200"
          >
            {error}
          </div>
        )}

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("identifierLabel")}</span>
          <input
            className="field"
            type="text"
            autoComplete="username"
            placeholder={t("identifierPlaceholder")}
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            required
          />
        </label>

        <label className="block text-start">
          <span className="mb-1 block text-sm font-medium">{t("passwordLabel")}</span>
          <div className="relative">
            <input
              className="field pe-11"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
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

        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
            />
            <span>{t("rememberMe")}</span>
          </label>
          <Link to="/forgot-password" className="font-medium text-saffron underline">
            {t("forgotPasswordLink")}
          </Link>
        </div>

        <button type="submit" disabled={busy} className="btn-primary w-full">
          <LogIn size={16} />
          {busy ? t("loggingIn") : t("loginButton")}
        </button>

        <div className="flex flex-col gap-2 pt-2 text-center text-sm">
          <p className="opacity-80">
            {t("noAccountPrompt")}{" "}
            <Link to="/signup" className="font-semibold text-saffron underline">
              {t("signupNav")}
            </Link>
          </p>
        </div>
      </form>
    </div>
  );
}
