export type Lang =
  | "en"
  | "te"
  | "hi"
  | "ta"
  | "kn"
  | "ml"
  | "bn"
  | "mr"
  | "gu"
  | "pa"
  | "or"
  | "ur"
  | "as";
export type Status = "eligible" | "not_eligible" | "needs_verification";
export type AgentStatus = "idle" | "running" | "completed" | "skipped" | "failed";

export interface Profile {
  age: number | null;
  state: string | null;
  district: string | null;
  occupation: string | null;
  annual_income: number | null;
  education: string | null;
  category: string | null;
  gender: string | null;
  needs: string[];
}

export interface ParsedEligibilityHints {
  age_min?: number | null;
  age_max?: number | null;
  gender?: string | null;
  caste?: string[];
  income_max?: number | null;
  residence?: string | null;
  eligible_states?: string[];
  disability?: boolean | null;
  bpl?: boolean | null;
}

export interface SchemeSourceMeta {
  source_dataset?: string;
  source_id?: string;
  myscheme_url?: string | null;
  ministry?: string | null;
  department?: string | null;
  beneficiary_type?: string | null;
  scraped_at?: string | null;
  eligibility_text?: string;
  parsed_eligibility_hints?: ParsedEligibilityHints;
}

export interface Scheme {
  id: string;
  slug?: string;
  demo?: boolean;
  verification_status?: "needs_verification" | "verified" | "demo";
  level: "State" | "Central" | "Union Territory";
  jurisdiction_type?: string;
  state: string;
  category: string;
  categories?: string[];
  name: string;
  name_te?: string;
  summary: string;
  summary_te?: string;
  benefit?: string;
  benefit_te?: string;
  official_url: string | null;
  apply_url?: string | null;
  source_document: string;
  documents: { id: string; name: string; name_te?: string }[];
  steps: { title: string; title_te?: string; detail: string; detail_te?: string }[];
  source_meta?: SchemeSourceMeta;
}

export type ApplicationStatus = "Submitted" | "Under Review" | "Approved" | "Rejected";

export interface UploadedDocRecord {
  id: string;
  name: string;
  filename?: string | null;
}

export interface SavedApplication {
  application_id: string;
  scheme_id: string;
  scheme_name: string;
  scheme_level: string;
  scheme_state: string;
  eligibility_status: Status;
  official_apply_url: string | null;
  myscheme_url: string | null;
  status: ApplicationStatus;
  applicant_name: string;
  form_data: Record<string, string | number | null | undefined>;
  uploaded_docs: UploadedDocRecord[];
  created_at: string;
  updated_at: string;
}

export interface CatalogFacets {
  levels: string[];
  states: string[];
  union_territories: string[];
  all_states: string[];
  categories: string[];
  verification_statuses: string[];
}

export interface BrowseResponse {
  items: Scheme[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  facets: CatalogFacets;
}

export interface Attribution {
  dataset_name?: string;
  repository_url?: string;
  maintainer?: string;
  original_portal?: string;
  license?: string;
  license_url?: string;
  required_attribution_text?: string;
}

export interface Eligibility {
  scheme_id: string;
  status: Status;
  checks: {
    rule_id: string;
    condition: string;
    condition_te: string;
    passed: boolean | null;
    source_document: string;
    source_page: number;
  }[];
}

export interface Citation {
  document: string;
  page: number;
  scheme: string;
  demo: boolean;
}

export interface Message {
  role: "user" | "assistant";
  text: string;
  citations?: Citation[];
  schemeIds?: string[];
}

export interface ServerEvent {
  type: "agent" | "notice" | "token" | "reset" | "done" | "error";
  agent?: string;
  status?: AgentStatus;
  message?: string;
  text?: string;
  result?: { answer: string; citations: Citation[]; scheme_ids: string[] | null };
}

export interface AuthUser {
  id: number;
  full_name: string;
  email: string | null;
  mobile_number: string | null;
  preferred_language: Lang;
  age: number | null;
  gender: string | null;
  state: string | null;
  district: string | null;
  occupation_category: string | null;
  annual_income_range: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  user: AuthUser;
  csrf_token: string;
}

export interface SignupPayload {
  full_name: string;
  email?: string | null;
  mobile_number?: string | null;
  password: string;
  confirm_password: string;
  preferred_language: Lang;
  age?: number | null;
  gender?: string | null;
  state?: string | null;
  district?: string | null;
  occupation_category?: string | null;
  annual_income_range?: string | null;
}

export interface LoginPayload {
  identifier: string;
  password: string;
  remember_me: boolean;
}

export interface ProfileUpdatePayload {
  full_name?: string;
  preferred_language?: Lang;
  age?: number | null;
  gender?: string | null;
  state?: string | null;
  district?: string | null;
  occupation_category?: string | null;
  annual_income_range?: string | null;
}

export interface ForgotPasswordResponse {
  message: string;
  dev_reset_token?: string;
}
