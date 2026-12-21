import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useApp } from "../contexts/AppContext";
import { useAuth } from "../contexts/AuthContext";

function SessionCheckSpinner() {
  const { t } = useApp();
  return (
    <div className="glass mx-auto max-w-md p-8 text-center">
      <div className="mx-auto mb-3 h-8 w-8 animate-spin rounded-full border-2 border-saffron border-t-transparent" />
      <p className="text-sm font-medium opacity-80">{t("checkingSession")}</p>
    </div>
  );
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <SessionCheckSpinner />;
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <>{children}</>;
}

export function GuestOnlyRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <SessionCheckSpinner />;
  if (user) {
    const from = (location.state as { from?: { pathname?: string; search?: string } } | null)?.from;
    const target = from?.pathname ? `${from.pathname}${from.search ?? ""}` : "/profile";
    return <Navigate to={target} replace />;
  }
  return <>{children}</>;
}

export function AdminRoute({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <SessionCheckSpinner />;
  if (!user) {
    return <Navigate to="/admin/login" replace state={{ from: location }} />;
  }
  if (user.role !== "admin") {
    return <Navigate to="/admin/login?forbidden=1" replace />;
  }
  return <>{children}</>;
}
