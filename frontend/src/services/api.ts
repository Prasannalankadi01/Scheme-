import type {
  ApplicationStatus,
  Attribution,
  AuthResponse,
  AuthUser,
  BrowseResponse,
  Eligibility,
  ForgotPasswordResponse,
  Lang,
  LoginPayload,
  Profile,
  ProfileUpdatePayload,
  SavedApplication,
  Scheme,
  ServerEvent,
  SignupPayload,
  Status,
  UploadedDocRecord,
} from "../types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

let inMemoryCsrfToken: string | null = null;
let onUnauthorized: (() => void) | null = null;
let onCsrfUpdated: ((token: string | null) => void) | null = null;

export function setCsrfToken(token: string | null) {
  inMemoryCsrfToken = token;
  onCsrfUpdated?.(token);
}

export function getCsrfToken(): string | null {
  return inMemoryCsrfToken;
}

export function registerAuthCallbacks(callbacks: {
  onUnauthorized?: (() => void) | null;
  onCsrfUpdated?: ((token: string | null) => void) | null;
}) {
  onUnauthorized = callbacks.onUnauthorized ?? null;
  onCsrfUpdated = callbacks.onCsrfUpdated ?? null;
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const PUBLIC_AUTH_PATHS = new Set([
  "/api/auth/login",
  "/api/auth/signup",
  "/api/auth/forgot-password",
  "/api/auth/reset-password",
  "/api/auth/me",
]);

function isPublicAuthPath(url: string): boolean {
  const path = url.split("?")[0];
  return PUBLIC_AUTH_PATHS.has(path);
}

async function refreshCsrfToken(): Promise<string | null> {
  try {
    const res = await fetch("/api/auth/me", { credentials: "include" });
    if (!res.ok) return null;
    const data = (await res.json()) as AuthResponse;
    setCsrfToken(data.csrf_token);
    return data.csrf_token;
  } catch {
    return null;
  }
}

async function rawFetch(url: string, init: RequestInit = {}, canRetryCsrf = true): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (MUTATING_METHODS.has(method) && inMemoryCsrfToken && !headers.has("X-CSRF-Token")) {
    headers.set("X-CSRF-Token", inMemoryCsrfToken);
  }

  const response = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 403 && canRetryCsrf && MUTATING_METHODS.has(method) && !isPublicAuthPath(url)) {
    const refreshed = await refreshCsrfToken();
    if (refreshed) {
      const retryHeaders = new Headers(init.headers);
      retryHeaders.set("X-CSRF-Token", refreshed);
      return rawFetch(url, { ...init, headers: retryHeaders }, false);
    }
  }

  if (response.status === 401 && !isPublicAuthPath(url)) {
    setCsrfToken(null);
    onUnauthorized?.();
  }

  return response;
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await rawFetch(url, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const msg = typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(response.status, msg);
  }
  return response.json();
}

const jsonReq = (method: "POST" | "PUT" | "PATCH", body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const post = (body: unknown): RequestInit => jsonReq("POST", body);

export const api = {
  health: () => json<{ mode: "demo" | "gemini"; schemes: number; demo_mode?: boolean }>("/api/health"),
  attribution: () => json<Attribution>("/api/attribution"),
  schemes: (lang: Lang = "en") => json<Scheme[]>(`/api/schemes?lang=${lang}`),
  scheme: (id: string, lang: Lang = "en") =>
    json<Scheme>(`/api/schemes/${encodeURIComponent(id)}?lang=${lang}`),
  browseSchemes: (params: {
    lang?: Lang;
    q?: string;
    q_native?: string;
    level?: string;
    state?: string;
    category?: string;
    verification_status?: string;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    query.set("lang", params.lang ?? "en");
    Object.entries(params).forEach(([k, v]) => {
      if (k !== "lang" && v !== undefined && v !== "") query.set(k, String(v));
    });
    return json<BrowseResponse>(`/api/schemes/browse?${query.toString()}`);
  },
  eligibility: (profile: Profile, schemeIds?: string[]) =>
    json<Eligibility[]>("/api/eligibility", post({ profile, scheme_ids: schemeIds ?? null })),
  applications: () => json<SavedApplication[]>("/api/applications"),
  createApplication: (payload: {
    scheme_id: string;
    eligibility_status: Status;
    form_data: Record<string, unknown>;
    uploaded_docs: UploadedDocRecord[];
  }) => json<SavedApplication>("/api/applications", post(payload)),
  updateApplicationStatus: (applicationId: string, status: ApplicationStatus) =>
    json<SavedApplication>(
      `/api/applications/${encodeURIComponent(applicationId)}`,
      jsonReq("PATCH", { status }),
    ),
  applicationPdfUrl: (applicationId: string) =>
    `/api/applications/${encodeURIComponent(applicationId)}/pdf`,
  translate: (texts: string[], target_language: Lang, source_language?: Lang) =>
    json<{ translations: string[] }>(
      "/api/translate",
      post({ texts, target_language, ...(source_language ? { source_language } : {}) }),
    ),
  validateDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return json<{ status: string; pages: number }>("/api/documents/validate", {
      method: "POST",
      body: form,
    });
  },

  // Authentication & user profile
  authMe: async (): Promise<AuthResponse> => {
    const res = await json<AuthResponse>("/api/auth/me");
    setCsrfToken(res.csrf_token);
    return res;
  },
  signup: async (payload: SignupPayload): Promise<AuthResponse> => {
    const res = await json<AuthResponse>("/api/auth/signup", post(payload));
    setCsrfToken(res.csrf_token);
    return res;
  },
  login: async (payload: LoginPayload): Promise<AuthResponse> => {
    const res = await json<AuthResponse>("/api/auth/login", post(payload));
    setCsrfToken(res.csrf_token);
    return res;
  },
  logout: async (): Promise<{ status: string }> => {
    try {
      return await json<{ status: string }>("/api/auth/logout", { method: "POST" });
    } finally {
      setCsrfToken(null);
    }
  },
  forgotPassword: (identifier: string) =>
    json<ForgotPasswordResponse>("/api/auth/forgot-password", post({ identifier })),
  resetPassword: (payload: { token: string; new_password: string; confirm_password: string }) =>
    json<{ message: string }>("/api/auth/reset-password", post(payload)),
  changePassword: async (payload: {
    current_password: string;
    new_password: string;
    confirm_password: string;
  }): Promise<{ message: string; csrf_token: string }> => {
    const res = await json<{ message: string; csrf_token: string }>(
      "/api/auth/change-password",
      jsonReq("PUT", payload),
    );
    setCsrfToken(res.csrf_token);
    return res;
  },
  getProfile: () => json<{ user: AuthUser }>("/api/profile"),
  updateProfile: (payload: ProfileUpdatePayload) =>
    json<{ user: AuthUser }>("/api/profile", jsonReq("PUT", payload)),

  /** Reads the Server-Sent Events stream (POST, so EventSource cannot be used). */
  async ask(
    body: { message: string; profile: Profile; language: Lang },
    onEvent: (event: ServerEvent) => void,
    signal: AbortSignal,
  ) {
    const response = await rawFetch("/api/assistant/stream", { ...post(body), signal });
    if (!response.ok || !response.body) throw new ApiError(response.status, `HTTP ${response.status}`);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    let finished = false;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const parts = buffer.split("\n\n");
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        if (!part.startsWith("data: ")) continue;
        const event: ServerEvent = JSON.parse(part.slice(6));
        finished ||= event.type === "done" || event.type === "error";
        onEvent(event);
      }
    }
    if (!finished) throw new Error("The connection closed early");
  },
};
