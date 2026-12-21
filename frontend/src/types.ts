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
  disability_status?: "no" | "yes" | null;
  // Farmer extras
  land_owned_acres?: number | null;
  tenant_farmer?: "yes" | "no" | null;
  // Student extras
  student_class?: string | null;
  institution_type?: "government" | "private" | "aided" | null;
  last_exam_percentage?: number | null;
  // Fisherman extras
  fisheries_society_registered?: "yes" | "no" | null;
  owns_boat?: "yes" | "no" | null;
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
  summary: string;
  benefit?: string;
  official_url: string | null;
  officialUrl?: string | null;
  apply_url?: string | null;
  applyUrl?: string | null;
  apply_url_type?: "form" | "website" | "MyScheme only" | "offline";
  apply_mode?: "online" | "offline" | "myscheme";
  source_document: string;
  documents: { id: string; name: string }[];
  steps: { title: string; detail: string }[];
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
  user_id?: number | null;
  user_name?: string;
  user_contact?: string | null;
  scheme_id: string;
  scheme_name: string;
  scheme_level: string;
  scheme_state: string;
  eligibility_status: Status;
  official_apply_url: string | null;
  myscheme_url: string | null;
  status: ApplicationStatus;
  admin_remark?: string | null;
  reviewed_at?: string | null;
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
    field?: string;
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
  role?: "user" | "admin";
  applications_count?: number;
  documents_count?: number;
  created_at: string;
  updated_at: string;
}

export type DocumentStatus = "Pending" | "Verified" | "Rejected";

export interface StoredDocument {
  id: number;
  user_id: number;
  user_name?: string;
  user_contact?: string | null;
  scheme_id: string | null;
  doc_type_id: string;
  doc_label: string;
  original_filename: string;
  size_bytes: number;
  page_count: number;
  status: DocumentStatus;
  review_reason: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AnnouncementItem {
  id: number;
  title_en: string;
  title_te: string | null;
  body_en: string;
  body_te: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface PublicAnnouncement {
  id: number;
  title: string;
  body: string;
  language: "en" | "te";
  updated_at: string;
}

export interface AdminScheme {
  id: string;
  name: string;
  level: "State" | "Central" | "Union Territory";
  state: string;
  category: string;
  summary: string;
  benefit: string;
  official_url: string | null;
  apply_url: string | null;
  source_document: string;
  verification_status: "needs_verification" | "verified" | "demo";
  documents: { id: string; name: string }[];
  steps: { title: string; detail: string }[];
  eligibility_text: string;
  is_hidden: boolean;
  is_deleted: boolean;
  is_custom: boolean;
  view_count: number;
}

export interface AdminSchemesResponse {
  items: AdminScheme[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  facets: CatalogFacets;
}

export interface AdminDashboardData {
  totals: {
    users: number;
    active_users: number;
    blocked_users: number;
    schemes: number;
    hidden_schemes: number;
    custom_schemes: number;
    applications: number;
    documents: number;
    pending_documents: number;
    active_announcements: number;
  };
  applications_by_status: { status: ApplicationStatus; count: number }[];
  documents_by_status: { status: DocumentStatus; count: number }[];
  most_viewed_schemes: {
    scheme_id: string;
    name: string;
    category: string;
    state: string;
    view_count: number;
  }[];
  recent_applications: SavedApplication[];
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
