export interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
}

export interface DashboardSummary {
  kpis: {
    total_companies: number;
    unique_companies: number;
    companies_without_website: number;
    discovered_websites: number;
    discovered_emails: number;
    discovered_phones: number;
    discovered_socials: number;
    discovered_messengers: number;
    processed_companies: number;
    queued_companies: number;
    failed_companies: number;
    pending_dedup_candidates: number;
  };
  recent_batches: ImportBatch[];
  recent_jobs: SearchJobSummary[];
  api_usage: {
    requests_this_month: number;
    estimated_cost_usd_this_month: number;
  };
}

export interface ImportBatch {
  id: string;
  name: string;
  default_category: string | null;
  source_files?: Array<{ filename: string; size_bytes: number; rows: number; format: string }>;
  total_records: number;
  unique_companies: number;
  duplicate_records: number;
  contacts_found: number;
  status: string;
  errors?: Array<{ file: string; row: number; error: string }>;
  created_at: string;
  completed_at?: string | null;
}

export interface StagedFilePreview {
  filename: string;
  format: string;
  size_bytes: number;
  row_count: number;
  headers: string[];
  suggested_mapping: Record<string, string>;
  sample_rows: Array<Record<string, string>>;
}

export interface ImportPreviewResponse {
  staging_id: string;
  files: StagedFilePreview[];
  canonical_fields: string[];
}

export interface SocialLinkBadge {
  id: string;
  url: string;
  handle: string | null;
  status: string;
  confidence: string;
}

export interface MessengerLinkBadge {
  id: string;
  public_link: string;
  identifier: string | null;
  status: string;
}

export interface CompanyRow {
  id: string;
  canonical_name: string;
  categories: string[];
  location: string | null;
  city: string | null;
  country_code: string | null;
  website_url: string | null;
  primary_domain: string | null;
  website_status: string;
  has_https: boolean | null;
  primary_phone: string | null;
  phones_count: number;
  primary_email: string | null;
  emails_count: number;
  socials: Record<string, SocialLinkBadge[]>;
  messengers: Record<string, MessengerLinkBadge[]>;
  lead_score: number;
  overall_confidence: "High" | "Medium" | "Low";
  sources_count: number;
  processing_status: string;
  review_rating: number | null;
  review_count: number | null;
  last_checked_at: string | null;
  created_at: string;
}

export interface CompanyListResponse {
  items: CompanyRow[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SourceItem {
  id: string;
  entity_type?: string;
  entity_id?: string;
  source_type: string;
  source_url: string | null;
  evidence_snippet: string | null;
  discovered_at: string;
}

export interface ContactDetail {
  id: string;
  value_raw: string;
  value_normalized: string;
  role: string;
  country_code: string | null;
  is_primary: boolean;
  is_from_import: boolean;
  status: string;
  confidence: string;
  discovered_at: string;
  last_checked_at: string | null;
  sources: SourceItem[];
}

export interface CompanyDetail {
  overview: {
    id: string;
    canonical_name: string;
    normalized_name: string;
    categories: string[];
    primary_domain: string | null;
    website_url: string | null;
    website_status: string;
    has_https: boolean | null;
    primary_phone_e164: string | null;
    primary_phone_raw: string | null;
    primary_email: string | null;
    address_line: string | null;
    city: string | null;
    state: string | null;
    postal_code: string | null;
    country_code: string | null;
    latitude: number | null;
    longitude: number | null;
    place_id: string | null;
    cid: string | null;
    plus_code: string | null;
    google_maps_url: string | null;
    timezone: string | null;
    price_range: string | null;
    descriptions: string | null;
    overall_confidence: string;
    processing_status: string;
    last_checked_at: string | null;
    created_at: string;
  };
  raw_records: Array<{
    id: string;
    batch_id: string;
    source_filename: string;
    row_number: number;
    raw_payload: Record<string, unknown>;
    created_at: string;
  }>;
  website_scans: Array<{
    id: string;
    url_scanned: string;
    final_url: string | null;
    http_status: number | null;
    is_reachable: boolean;
    uses_https: boolean;
    redirect_chain: Array<Record<string, unknown>>;
    cross_domain_redirect: boolean;
    robots_allowed: boolean | null;
    has_contact_page: boolean;
    has_about_page: boolean;
    has_services_page: boolean;
    has_contact_form: boolean;
    appears_outdated: boolean;
    page_title: string | null;
    meta_description: string | null;
    tech_hints: Record<string, unknown>;
    pages_crawled: string[];
    error_message: string | null;
    scanned_at: string;
  }>;
  phones: ContactDetail[];
  emails: ContactDetail[];
  socials: Array<{
    id: string;
    platform: string;
    handle: string | null;
    url: string;
    is_official: boolean;
    status: string;
    confidence: string;
    discovered_at: string;
    last_checked_at: string | null;
    sources: SourceItem[];
  }>;
  messengers: Array<{
    id: string;
    platform: string;
    public_link: string;
    identifier: string | null;
    status: string;
    confidence: string;
    discovered_at: string;
    last_checked_at: string | null;
    sources: SourceItem[];
  }>;
  reviews: {
    review_count: number | null;
    review_rating: number | null;
    reviews_per_rating: Record<string, number> | null;
    open_hours: Record<string, string[]> | null;
    owner_info: Record<string, unknown> | null;
  };
  intelligence: {
    lead_score: number;
    score_breakdown: {
      total_score: number;
      disclaimer?: string;
      signals: Array<{ key: string; label: string; triggered: boolean; points: number; reason: string }>;
    } | null;
    ai_summary: string | null;
    ai_analysis: {
      provider: string;
      ai_configured: boolean;
      business_focus: string;
      website_needs: string[];
      recommendations: string[];
      score_explanation: string;
      warning?: string | null;
    } | null;
  };
  sources: SourceItem[];
  search_history: Array<{
    id: string;
    provider: string;
    query: string;
    purpose: string;
    selected_url: string | null;
    results_count: number;
    created_at: string;
  }>;
  verification_history: Array<{
    id: string;
    entity_type: string;
    action: string;
    previous_value: Record<string, unknown> | null;
    new_value: Record<string, unknown> | null;
    actor: string;
    notes: string | null;
    created_at: string;
  }>;
  custom_fields: Array<{ key: string; value: unknown; source: string; updated_at: string }>;
}

export interface SearchJobSummary {
  id: string;
  job_type: string;
  status: string;
  total_items: number;
  processed_items: number;
  succeeded_items: number;
  failed_items: number;
  skipped_items?: number;
  last_error?: string | null;
  started_at?: string | null;
  paused_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface ApiIntegrationItem {
  provider_key: string;
  category: string;
  display_name: string;
  is_enabled: boolean;
  status: string;
  has_api_key: boolean;
  api_key_masked: string | null;
  config_json: Record<string, unknown>;
  rate_limit_rpm: number;
  daily_request_limit: number;
  monthly_budget_usd: number;
  requests_today: number;
  month_spend_usd: number;
  last_error: string | null;
  updated_at: string;
}
