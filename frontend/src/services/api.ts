import type {
  AdminDashboardData,
  AdminScheme,
  AdminSchemesResponse,
  AnnouncementItem,
  ApplicationStatus,
  Attribution,
  AuthResponse,
  AuthUser,
  BrowseResponse,
  DocumentStatus,
  Eligibility,
  ForgotPasswordResponse,
  Lang,
  LoginPayload,
  Profile,
  ProfileUpdatePayload,
  PublicAnnouncement,
  SavedApplication,
  Scheme,
  ServerEvent,
  SignupPayload,
  Status,
  StoredDocument,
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
    include_central?: boolean;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    query.set("lang", params.lang ?? "en");
    Object.entries(params).forEach(([k, v]) => {
      if (k !== "lang" && v !== undefined && v !== "" && v !== false) query.set(k, String(v));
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
  uploadDocument: (file: File, docTypeId: string, docLabel: string, schemeId?: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type_id", docTypeId);
    form.append("doc_label", docLabel);
    if (schemeId) form.append("scheme_id", schemeId);
    return json<StoredDocument>("/api/documents/upload", {
      method: "POST",
      body: form,
    });
  },
  myDocuments: () => json<StoredDocument[]>("/api/documents"),
  deleteDocument: (docId: number) =>
    json<{ status: string; id: number }>(`/api/documents/${docId}`, { method: "DELETE" }),
  documentFileUrl: (docId: number) => `/api/documents/${docId}/file`,
  announcements: (lang: Lang = "en") =>
    json<PublicAnnouncement[]>(`/api/announcements?lang=${lang}`),

  // Admin Panel API
  adminDashboard: () => json<AdminDashboardData>("/api/admin/dashboard"),
  adminSchemes: (params: {
    q?: string;
    category?: string;
    state?: string;
    level?: string;
    visibility?: "all" | "active" | "hidden";
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") query.set(k, String(v));
    });
    return json<AdminSchemesResponse>(`/api/admin/schemes?${query.toString()}`);
  },
  adminCreateScheme: (payload: Record<string, unknown>) =>
    json<AdminScheme>("/api/admin/schemes", post(payload)),
  adminUpdateScheme: (schemeId: string, payload: Record<string, unknown>) =>
    json<AdminScheme>(`/api/admin/schemes/${encodeURIComponent(schemeId)}`, jsonReq("PUT", payload)),
  adminSetSchemeVisibility: (schemeId: string, is_hidden: boolean) =>
    json<{ scheme_id: string; is_hidden: boolean }>(
      `/api/admin/schemes/${encodeURIComponent(schemeId)}/visibility`,
      jsonReq("PATCH", { is_hidden }),
    ),
  adminDeleteScheme: (schemeId: string) =>
    json<{ status: string; scheme_id: string }>(
      `/api/admin/schemes/${encodeURIComponent(schemeId)}`,
      { method: "DELETE" },
    ),
  adminUsers: (q?: string) =>
    json<AuthUser[]>(`/api/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  adminUserDetail: (userId: number) =>
    json<{ user: AuthUser; applications: SavedApplication[]; documents: StoredDocument[] }>(
      `/api/admin/users/${userId}`,
    ),
  adminSetUserActive: (userId: number, is_active: boolean) =>
    json<AuthUser>(`/api/admin/users/${userId}/block`, jsonReq("PATCH", { is_active })),
  adminApplications: (params?: { q?: string; status?: string }) => {
    const query = new URLSearchParams();
    if (params?.q) query.set("q", params.q);
    if (params?.status) query.set("status", params.status);
    const qs = query.toString();
    return json<SavedApplication[]>(`/api/admin/applications${qs ? `?${qs}` : ""}`);
  },
  adminUpdateApplication: (applicationId: string, status: ApplicationStatus, admin_remark?: string) =>
    json<SavedApplication>(
      `/api/admin/applications/${encodeURIComponent(applicationId)}`,
      jsonReq("PATCH", { status, admin_remark }),
    ),
  adminDocuments: (params?: { q?: string; status?: string }) => {
    const query = new URLSearchParams();
    if (params?.q) query.set("q", params.q);
    if (params?.status) query.set("status", params.status);
    const qs = query.toString();
    return json<StoredDocument[]>(`/api/admin/documents${qs ? `?${qs}` : ""}`);
  },
  adminReviewDocument: (docId: number, status: DocumentStatus, review_reason?: string) =>
    json<StoredDocument>(
      `/api/admin/documents/${docId}`,
      jsonReq("PATCH", { status, review_reason }),
    ),
  adminAnnouncements: () => json<AnnouncementItem[]>("/api/admin/announcements"),
  adminCreateAnnouncement: (payload: {
    title_en: string;
    title_te?: string | null;
    body_en: string;
    body_te?: string | null;
    is_active: boolean;
  }) => json<AnnouncementItem>("/api/admin/announcements", post(payload)),
  adminUpdateAnnouncement: (
    id: number,
    payload: {
      title_en: string;
      title_te?: string | null;
      body_en: string;
      body_te?: string | null;
      is_active: boolean;
    },
  ) => json<AnnouncementItem>(`/api/admin/announcements/${id}`, jsonReq("PUT", payload)),
  adminDeleteAnnouncement: (id: number) =>
    json<{ status: string; id: number }>(`/api/admin/announcements/${id}`, { method: "DELETE" }),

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
