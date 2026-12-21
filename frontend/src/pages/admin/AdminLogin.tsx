import { ArrowLeft, Eye, EyeOff, Lock, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../../contexts/AuthContext";
import { ApiError } from "../../services/api";

export default function AdminLogin() {
  const { user, loading, login, logout } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const forbidden = params.get("forbidden") === "1";

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(
    forbidden ? "This account does not have admin access. Please sign in with an admin account." : "",
  );

  if (!loading && user?.role === "admin") {
    return <Navigate to="/admin" replace />;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!identifier.trim() || !password) {
      setError("Please enter your admin email/mobile and password.");
      return;
    }
    setBusy(true);
    try {
      const signedIn = await login({
        identifier: identifier.trim(),
        password,
        remember_me: false,
      });
      if (signedIn.role !== "admin") {
        await logout();
        setError("Access denied. Only accounts with the admin role can open the Admin Panel.");
        return;
      }
      navigate("/admin", { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError("Too many login attempts. Please try again later.");
      } else {
        setError(err instanceof Error ? err.message : "Invalid credentials");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-paper px-4 py-12 dark:bg-navy">
      <div className="tricolor fixed inset-x-0 top-0 h-1.5" aria-hidden="true" />
      <div className="mx-auto w-full max-w-md space-y-6">
        <div className="text-center">
          <span className="mx-auto mb-3 grid h-14 w-14 place-items-center rounded-2xl bg-saffron/20 text-saffron shadow-sm">
            <ShieldCheck size={30} />
          </span>
          <h1 className="text-3xl font-extrabold text-ink dark:text-white">Admin Sign In</h1>
          <p className="mt-1 text-sm opacity-75">
            JanSahayak AI Management Console · Authorized administrators only
          </p>
        </div>

        <form className="glass space-y-4 p-6" onSubmit={handleSubmit} noValidate>
          {error && (
            <div
              role="alert"
              className="rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200"
            >
              {error}
            </div>
          )}

          <label className="block">
            <span className="mb-1 block text-sm font-medium">Admin Email or Mobile</span>
            <input
              className="field"
              type="text"
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="admin@example.com"
              required
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-sm font-medium">Password</span>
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
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute inset-y-0 end-2 flex items-center px-1.5 text-slate-500 hover:text-ink dark:text-slate-300 dark:hover:text-white"
              >
                {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </label>

          <button type="submit" disabled={busy} className="btn-primary w-full">
            <Lock size={16} />
            {busy ? "Signing in..." : "Sign in to Admin Panel"}
          </button>

          <p className="text-center text-xs opacity-60">
            Role verification is enforced on the backend for every admin request.
          </p>
        </form>

        <div className="text-center">
          <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-saffron hover:underline">
            <ArrowLeft size={15} /> Back to JanSahayak AI
          </Link>
        </div>
      </div>
    </div>
  );
}
