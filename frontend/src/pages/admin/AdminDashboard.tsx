import { ArrowRight, Landmark, RefreshCw, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import type { AdminDashboardData } from "../../types";

export default function AdminDashboard() {
  const [data, setData] = useState<AdminDashboardData | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setState("loading");
    setError("");
    try {
      setData(await api.adminDashboard());
      setState("ready");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
      setState("error");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (state === "loading") {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="skeleton h-10 w-48" />
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="skeleton h-28" />
          <div className="skeleton h-28" />
          <div className="skeleton h-28" />
        </div>
      </div>
    );
  }

  if (state === "error" || !data) {
    return (
      <div className="glass space-y-3 p-8 text-center" role="alert">
        <p className="text-sm text-rose-500">{error || "Could not load dashboard."}</p>
        <button type="button" className="btn-primary text-sm" onClick={load}>
          <RefreshCw size={14} /> Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">Dashboard</h1>
        <button type="button" className="btn-ghost !py-1.5 text-sm" onClick={load}>
          <RefreshCw size={14} /> Refresh
        </button>
      </div>

      {/* Minimal stat cards */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="glass p-5">
          <p className="text-xs font-medium opacity-65">Total Users</p>
          <p className="mt-2 text-3xl font-bold">{data.totals.users.toLocaleString()}</p>
          <p className="mt-1 text-xs opacity-60">
            {data.totals.active_users} active · {data.totals.blocked_users} blocked
          </p>
        </div>

        <div className="glass p-5">
          <p className="text-xs font-medium opacity-65">Active Schemes</p>
          <p className="mt-2 text-3xl font-bold">{data.totals.schemes.toLocaleString()}</p>
          <p className="mt-1 text-xs opacity-60">{data.totals.custom_schemes} custom added</p>
        </div>

        <div className="glass p-5">
          <p className="text-xs font-medium opacity-65">Hidden Schemes</p>
          <p className="mt-2 text-3xl font-bold">{data.totals.hidden_schemes.toLocaleString()}</p>
          <p className="mt-1 text-xs opacity-60">Not shown to users</p>
        </div>
      </div>

      {/* Direct links */}
      <div className="grid gap-4 sm:grid-cols-2">
        <Link
          to="/admin/schemes"
          className="glass flex items-center justify-between gap-3 p-5 transition hover:border-saffron"
        >
          <div className="flex items-center gap-3">
            <Landmark size={20} className="text-saffron" />
            <div>
              <p className="font-semibold">Manage Schemes</p>
              <p className="text-xs opacity-65">Add, edit, hide or delete schemes</p>
            </div>
          </div>
          <ArrowRight size={16} className="opacity-50" />
        </Link>

        <Link
          to="/admin/users"
          className="glass flex items-center justify-between gap-3 p-5 transition hover:border-saffron"
        >
          <div className="flex items-center gap-3">
            <Users size={20} className="text-india-green dark:text-emerald-brand" />
            <div>
              <p className="font-semibold">Users</p>
              <p className="text-xs opacity-65">View profiles and block or unblock</p>
            </div>
          </div>
          <ArrowRight size={16} className="opacity-50" />
        </Link>
      </div>
    </div>
  );
}
