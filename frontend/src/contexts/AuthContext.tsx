import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { isLang } from "../languages";
import { api, registerAuthCallbacks, setCsrfToken as setApiCsrfToken } from "../services/api";
import type {
  AuthUser,
  Lang,
  LoginPayload,
  ProfileUpdatePayload,
  SignupPayload,
} from "../types";
import { authUserToProfile, useApp } from "./AppContext";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  csrfToken: string | null;
  sessionExpired: boolean;
  clearSessionExpired: () => void;
  login: (payload: LoginPayload) => Promise<AuthUser>;
  signup: (payload: SignupPayload) => Promise<AuthUser>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<AuthUser | null>;
  updateUserProfile: (payload: ProfileUpdatePayload) => Promise<AuthUser>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const { applyLang, registerLanguagePersist, setAuthProfile } = useApp();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [csrfToken, setCsrfToken] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);

  const userRef = useRef<AuthUser | null>(null);
  userRef.current = user;

  const applyUserSession = useCallback(
    (nextUser: AuthUser, nextCsrf?: string | null) => {
      setUser(nextUser);
      setSessionExpired(false);
      setAuthProfile(authUserToProfile(nextUser));
      if (isLang(nextUser.preferred_language)) {
        applyLang(nextUser.preferred_language);
      }
      if (nextCsrf !== undefined) {
        setCsrfToken(nextCsrf);
        setApiCsrfToken(nextCsrf);
      }
    },
    [applyLang, setAuthProfile],
  );

  const clearUserSession = useCallback(
    (expired: boolean) => {
      setUser(null);
      setCsrfToken(null);
      setApiCsrfToken(null);
      setAuthProfile(null);
      setSessionExpired(expired);
    },
    [setAuthProfile],
  );

  useEffect(() => {
    registerAuthCallbacks({
      onUnauthorized: () => {
        if (userRef.current) {
          clearUserSession(true);
        }
      },
      onCsrfUpdated: (tok) => {
        setCsrfToken(tok);
      },
    });
    return () => {
      registerAuthCallbacks({});
    };
  }, [clearUserSession]);

  useEffect(() => {
    registerLanguagePersist((nextLang: Lang) => {
      const current = userRef.current;
      if (!current || current.preferred_language === nextLang) return;
      // Switch UI immediately; persist silently in background without blocking or looping on error
      setUser((prev) => (prev ? { ...prev, preferred_language: nextLang } : prev));
      api
        .updateProfile({ preferred_language: nextLang })
        .then(({ user: updated }) => {
          setUser(updated);
          setAuthProfile(authUserToProfile(updated));
        })
        .catch(() => {
          /* localStorage choice already applied; ignore background persistence failure */
        });
    });
    return () => registerLanguagePersist(null);
  }, [registerLanguagePersist, setAuthProfile]);

  const refreshUser = useCallback(async (): Promise<AuthUser | null> => {
    try {
      const res = await api.authMe();
      applyUserSession(res.user, res.csrf_token);
      return res.user;
    } catch {
      clearUserSession(false);
      return null;
    }
  }, [applyUserSession, clearUserSession]);

  useEffect(() => {
    let active = true;
    api
      .authMe()
      .then((res) => {
        if (!active) return;
        applyUserSession(res.user, res.csrf_token);
      })
      .catch(() => {
        if (!active) return;
        clearUserSession(false);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [applyUserSession, clearUserSession]);

  const login = useCallback(
    async (payload: LoginPayload): Promise<AuthUser> => {
      const res = await api.login(payload);
      applyUserSession(res.user, res.csrf_token);
      return res.user;
    },
    [applyUserSession],
  );

  const signup = useCallback(
    async (payload: SignupPayload): Promise<AuthUser> => {
      const res = await api.signup(payload);
      applyUserSession(res.user, res.csrf_token);
      return res.user;
    },
    [applyUserSession],
  );

  const logout = useCallback(async (): Promise<void> => {
    try {
      await api.logout();
    } finally {
      clearUserSession(false);
    }
  }, [clearUserSession]);

  const updateUserProfile = useCallback(
    async (payload: ProfileUpdatePayload): Promise<AuthUser> => {
      const res = await api.updateProfile(payload);
      applyUserSession(res.user);
      return res.user;
    },
    [applyUserSession],
  );

  const clearSessionExpired = useCallback(() => setSessionExpired(false), []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        csrfToken,
        sessionExpired,
        clearSessionExpired,
        login,
        signup,
        logout,
        refreshUser,
        updateUserProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
