import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  Landmark,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  Users,
  ClipboardCheck,
  FileCheck2,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useApp } from "../../contexts/AppContext";
import { useAuth } from "../../contexts/AuthContext";
import { LANGUAGES } from "../../languages";
import type { Lang } from "../../types";

const NAV_ITEMS = [
  { to: "/admin", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/admin/schemes", label: "Manage Schemes", icon: Landmark, end: false },
  { to: "/admin/users", label: "Users", icon: Users, end: false },
];

export default function AdminLayout({ children }: { children: ReactNode }) {
  const { lang, setLang, dark, setDark } = useApp();
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  async function handleLogout() {
    await logout();
    navigate("/admin/login", { replace: true });
  }

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4 dark:border-white/10">
        <div className="flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-saffron/20 text-saffron">
            <ShieldCheck size={20} />
          </span>
          <div>
            <p className="text-sm font-extrabold leading-tight text-ink dark:text-white">
              JanSahayak Admin
            </p>
            <p className="text-[11px] opacity-60">Management Console</p>
          </div>
        </div>
        <button
          type="button"
          className="rounded-lg p-1.5 hover:bg-slate-100 lg:hidden dark:hover:bg-white/10"
          onClick={() => setSidebarOpen(false)}
          aria-label="Close sidebar"
        >
          <X size={18} />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Admin navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setSidebarOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition ${
                isActive
                  ? "bg-saffron/20 text-ink dark:bg-saffron/15 dark:text-saffron"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/10"
              }`
            }
          >
            <Icon size={18} className="shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-slate-200 p-3 dark:border-white/10">
        <NavLink
          to="/"
          className="flex items-center gap-2.5 rounded-xl px-3.5 py-2 text-sm font-medium text-slate-600 transition hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/10"
        >
          <ArrowLeft size={16} /> Back to Citizen Site
        </NavLink>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-paper text-slate-900 dark:bg-navy dark:text-slate-100">
      <div className="tricolor fixed inset-x-0 top-0 z-50 h-1" aria-hidden="true" />

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-slate-200 bg-white pt-1 lg:block dark:border-white/10 dark:bg-navy/95">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      <AnimatePresence>
        {sidebarOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setSidebarOpen(false)}
              className="fixed inset-0 z-40 bg-black/40 backdrop-blur-xs lg:hidden"
            />
            <motion.aside
              initial={{ x: -260 }}
              animate={{ x: 0 }}
              exit={{ x: -260 }}
              transition={{ type: "spring", stiffness: 320, damping: 32 }}
              className="fixed inset-y-0 left-0 z-50 w-64 border-r border-slate-200 bg-white pt-1 shadow-xl lg:hidden dark:border-white/10 dark:bg-navy"
            >
              {sidebarContent}
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      {/* Main area */}
      <div className="flex min-h-screen flex-col pt-1 lg:pl-64">
        <header className="sticky top-1 z-20 flex flex-wrap items-center gap-2 border-b border-slate-200 bg-white/95 px-4 py-3 backdrop-blur dark:border-white/10 dark:bg-navy/95">
          <button
            type="button"
            className="btn-ghost !px-2.5 !py-2 lg:hidden"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open sidebar"
          >
            <Menu size={18} />
          </button>

          <p className="me-auto text-sm font-semibold opacity-75">
            {NAV_ITEMS.find((i) =>
              i.end ? location.pathname === i.to : location.pathname.startsWith(i.to),
            )?.label ?? "Admin"}
          </p>

          <select
            className="field !w-auto !px-2.5 !py-1.5 text-sm"
            value={lang}
            aria-label="Language"
            onChange={(e) => setLang(e.target.value as Lang)}
          >
            {LANGUAGES.filter((l) => l.code === "en" || l.code === "te").map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="btn-ghost !px-2.5 !py-2"
            onClick={() => setDark(!dark)}
            aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
          >
            {dark ? <Sun size={16} /> : <Moon size={16} />}
          </button>

          <span className="hidden rounded-full bg-saffron/15 px-3 py-1 text-xs font-bold text-ink sm:inline-block dark:text-saffron">
            {user?.full_name ?? "Admin"}
          </span>

          <button
            type="button"
            className="btn-ghost !px-3 !py-1.5 text-sm"
            onClick={handleLogout}
          >
            <LogOut size={15} />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2 }}
          >
            {children}
          </motion.div>
        </main>
      </div>
    </div>
  );
}
