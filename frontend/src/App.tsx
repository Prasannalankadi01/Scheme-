import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { Landmark, LogIn, LogOut, Moon, Sun, User, UserPlus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { GuestOnlyRoute, ProtectedRoute, AdminRoute } from "./components/ProtectedRoute";
import { useApp } from "./contexts/AppContext";
import { useAuth } from "./contexts/AuthContext";
import type { Key } from "./i18n";
import { LANGUAGES } from "./languages";
import Applications from "./pages/Applications";
import ApplyFlow from "./pages/ApplyFlow";
import Assistant from "./pages/Assistant";
import Checklist from "./pages/Checklist";
import ForgotPassword from "./pages/ForgotPassword";
import Guide from "./pages/Guide";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import ProfilePage from "./pages/Profile";
import ResetPassword from "./pages/ResetPassword";
import Schemes from "./pages/Schemes";
import Signup from "./pages/Signup";
import AdminDashboard from "./pages/admin/AdminDashboard";
import AdminLayout from "./pages/admin/AdminLayout";
import AdminLogin from "./pages/admin/AdminLogin";
import AdminSchemes from "./pages/admin/AdminSchemes";
import AdminUsers from "./pages/admin/AdminUsers";
import AdminApplications from "./pages/admin/AdminApplications";
import AdminDocuments from "./pages/admin/AdminDocuments";
import AdminAnnouncements from "./pages/admin/AdminAnnouncements";
import { api } from "./services/api";
import type { Lang } from "./types";

const links: [string, Key][] = [
  ["/", "home"], ["/profile", "profile"], ["/assistant", "assistant"],
  ["/schemes", "schemes"], ["/documents", "checklist"], ["/apply", "guide"],
  ["/applications", "applicationsNav"],
];

export default function App() {
  const { t, lang, setLang, dark, setDark } = useApp();
  const { user, loading: authLoading, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [mode, setMode] = useState("demo");
  const [bannerOpen, setBannerOpen] = useState<boolean>(() => {
    try { return sessionStorage.getItem("banner-dismissed") !== "1"; } catch { return true; }
  });

  useEffect(() => { api.health().then((h) => setMode(h.mode)).catch(() => { }); }, []);
  useEffect(() => { window.scrollTo(0, 0); }, [location.pathname]);

  const dismissBanner = () => {
    setBannerOpen(false);
    try { sessionStorage.setItem("banner-dismissed", "1"); } catch { /* ignore */ }
  };

  async function handleLogout() {
    await logout();
    navigate("/", { replace: true });
  }

  if (location.pathname.startsWith("/admin")) {
    return (
      <MotionConfig reducedMotion="user">
        <Routes location={location}>
          <Route path="/admin/login" element={<AdminLogin />} />
          <Route
            path="/admin"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminDashboard />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/schemes"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminSchemes />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/users"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminUsers />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/applications"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminApplications />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/documents"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminDocuments />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/announcements"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminAnnouncements />
                </AdminLayout>
              </AdminRoute>
            }
          />
          <Route
            path="/admin/*"
            element={
              <AdminRoute>
                <AdminLayout>
                  <AdminDashboard />
                </AdminLayout>
              </AdminRoute>
            }
          />
        </Routes>
      </MotionConfig>
    );
  }

  return (
    <MotionConfig reducedMotion="user">
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 shadow-sm backdrop-blur dark:border-white/10 dark:bg-navy/95">
        <div className="tricolor h-1.5" aria-hidden="true" />
        <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
          <NavLink to="/" className="me-auto flex items-center gap-2 text-lg font-extrabold text-ink dark:text-white">
            <Landmark className="text-saffron" /> JanSahayak <span className="text-india-green dark:text-emerald-brand">AI</span>
          </NavLink>

          <select
            className="field !w-auto !px-2.5 !py-1.5 text-sm font-medium"
            value={lang}
            aria-label={t("languageLabel")}
            onChange={(e) => setLang(e.target.value as Lang)}
          >
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>

          <button
            className="btn-ghost !px-2.5 !py-2"
            onClick={() => setDark(!dark)}
            aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
            title={dark ? "Light theme" : "Dark theme"}
          >
            {dark ? <Sun size={16} /> : <Moon size={16} />}
          </button>

          {!authLoading && (
            <div className="flex flex-wrap items-center gap-2">
              {user ? (
                <>
                  <NavLink
                    to="/profile"
                    className="inline-flex max-w-[160px] items-center gap-1.5 truncate rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-sm font-semibold text-ink hover:border-saffron dark:border-white/20 dark:bg-white/5 dark:text-slate-100"
                    title={user.full_name}
                  >
                    <User size={15} className="shrink-0 text-saffron" />
                    <span className="truncate">{user.full_name}</span>
                  </NavLink>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="btn-ghost !px-2.5 !py-1.5 text-sm"
                  >
                    <LogOut size={15} />
                    <span>{t("logoutNav")}</span>
                  </button>
                </>
              ) : (
                <>
                  <NavLink to="/login" className="btn-ghost !px-3 !py-1.5 text-sm">
                    <LogIn size={15} />
                    <span>{t("loginNav")}</span>
                  </NavLink>
                  <NavLink to="/signup" className="btn-primary !px-3 !py-1.5 text-sm">
                    <UserPlus size={15} />
                    <span>{t("signupNav")}</span>
                  </NavLink>
                </>
              )}
            </div>
          )}

          <div className="order-last flex w-full gap-1 overflow-x-auto lg:order-none lg:w-auto">
            {links.map(([to, key]) => (
              <NavLink key={to} to={to} end className={({ isActive }) =>
                `whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition ${isActive
                  ? "bg-saffron/20 font-semibold text-ink dark:bg-saffron/15 dark:text-saffron"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/10"
                }`}>
                {t(key)}
              </NavLink>
            ))}
          </div>
        </nav>
        {bannerOpen && (
          <div className="flex items-center justify-center gap-2 border-t border-amber-200 bg-amber-50 px-4 py-1.5 text-xs font-medium text-amber-900 dark:border-white/10 dark:bg-amber-400/15 dark:text-amber-100">
            <p className="text-center">
              {t("infoBanner")}{mode === "gemini" ? " · Gemini AI active" : ""}
            </p>
            <button
              onClick={dismissBanner}
              aria-label="Dismiss notice"
              className="shrink-0 rounded p-0.5 hover:bg-amber-200/60 dark:hover:bg-white/10"
            >
              <X size={14} />
            </button>
          </div>
        )}
      </header>

      <AnimatePresence mode="wait">
        <motion.main key={location.pathname} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -12 }} transition={{ duration: 0.22 }} className="mx-auto max-w-6xl px-4 py-8">
          <Routes location={location}>
            <Route path="/" element={<Landing />} />
            <Route path="/assistant" element={<ProtectedRoute><Assistant /></ProtectedRoute>} />
            <Route path="/schemes" element={<ProtectedRoute><Schemes /></ProtectedRoute>} />
            <Route path="/apply" element={<ProtectedRoute><Guide /></ProtectedRoute>} />

            <Route path="/login" element={<GuestOnlyRoute><Login /></GuestOnlyRoute>} />
            <Route path="/signup" element={<GuestOnlyRoute><Signup /></GuestOnlyRoute>} />
            <Route path="/forgot-password" element={<GuestOnlyRoute><ForgotPassword /></GuestOnlyRoute>} />
            <Route path="/reset-password" element={<GuestOnlyRoute><ResetPassword /></GuestOnlyRoute>} />

            <Route path="/profile" element={<ProtectedRoute><ProfilePage /></ProtectedRoute>} />
            <Route path="/documents" element={<ProtectedRoute><Checklist /></ProtectedRoute>} />
            <Route path="/apply-flow" element={<ProtectedRoute><ApplyFlow /></ProtectedRoute>} />
            <Route path="/applications" element={<ProtectedRoute><Applications /></ProtectedRoute>} />
            <Route path="*" element={<Landing />} />
          </Routes>
        </motion.main>
      </AnimatePresence>

      <footer className="mt-8 border-t border-slate-200 bg-white dark:border-white/10 dark:bg-transparent">
        <div className="tricolor h-1" aria-hidden="true" />
        <div className="space-y-1 px-4 py-6 text-center text-xs text-slate-600 dark:text-slate-300">
          <p>
            Scheme catalog data by{" "}
            <a className="underline" href="https://schemefit.com" target="_blank" rel="noopener noreferrer">SmartDuke Technologies</a>{" "}
            (originally from{" "}
            <a className="underline" href="https://www.myscheme.gov.in" target="_blank" rel="noopener noreferrer">myScheme</a>) ·{" "}
            <a className="underline" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>
          </p>
          <p>{t("footer")}</p>
        </div>
      </footer>
    </MotionConfig>
  );
}
