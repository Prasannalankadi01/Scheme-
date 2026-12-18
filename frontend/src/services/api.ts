import type {
  ApplicationStatus,
  Attribution,
  BrowseResponse,
  Eligibility,
  Lang,
  Profile,
  SavedApplication,
  Scheme,
  ServerEvent,
  Status,
  UploadedDocRecord,
} from "../types";

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`);
  }
  return response.json();
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => json<{ mode: "demo" | "gemini"; schemes: number; demo_mode?: boolean }>("/api/health"),
  attribution: () => json<Attribution>("/api/attribution"),
  schemes: () => json<Scheme[]>("/api/schemes"),
  scheme: (id: string) => json<Scheme>(`/api/schemes/${encodeURIComponent(id)}`),
  browseSchemes: (params: {
    q?: string;
    level?: string;
    state?: string;
    category?: string;
    verification_status?: string;
    page?: number;
    page_size?: number;
  }) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") query.set(k, String(v));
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
    json<SavedApplication>(`/api/applications/${encodeURIComponent(applicationId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),
  applicationPdfUrl: (applicationId: string) =>
    `/api/applications/${encodeURIComponent(applicationId)}/pdf`,
  translate: (texts: string[], target_language: Lang) =>
    json<{ translations: string[] }>("/api/translate", post({ texts, target_language })),
  validateDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return json<{ status: string; pages: number }>("/api/documents/validate", {
      method: "POST",
      body: form,
    });
  },
  /** Reads the Server-Sent Events stream (POST, so EventSource cannot be used). */
  async ask(
    body: { message: string; profile: Profile; language: Lang },
    onEvent: (event: ServerEvent) => void,
    signal: AbortSignal,
  ) {
    const response = await fetch("/api/assistant/stream", { ...post(body), signal });
    if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);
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
