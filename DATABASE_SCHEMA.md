# LeadForge — Database Schema

All tables use UUID primary keys (or BigInteger for high-volume append logs) and UTC timestamps (`TIMESTAMPTZ`).

## 1. Authentication & Workspace
### `users`
- `id` (UUID PK)
- `email` (VARCHAR(255) UNIQUE NOT NULL)
- `full_name` (VARCHAR(255))
- `password_hash` (TEXT NOT NULL)
- `role` (VARCHAR(32): `admin`, `operator`, `viewer`)
- `is_active` (BOOLEAN DEFAULT TRUE)
- `created_at`, `updated_at`

## 2. Import & Raw Preservation
### `import_batches`
- `id` (UUID PK)
- `user_id` (UUID FK -> `users.id`)
- `name` (VARCHAR(255) NOT NULL)
- `default_category` (VARCHAR(255))
- `source_files` (JSONB: `[{"filename": str, "size_bytes": int, "rows": int, "format": "csv"|"xlsx"}]`)
- `column_mappings` (JSONB: `{filename: {raw_col: canonical_or_extra}}`)
- `total_records` (INT DEFAULT 0)
- `unique_companies` (INT DEFAULT 0)
- `duplicate_records` (INT DEFAULT 0)
- `contacts_found` (INT DEFAULT 0)
- `status` (VARCHAR(32): `pending`, `processing`, `completed`, `completed_with_errors`, `failed`)
- `errors` (JSONB: list of row/file errors)
- `created_at`, `completed_at`

### `raw_import_records`
- `id` (UUID PK)
- `batch_id` (UUID FK -> `import_batches.id` ON DELETE CASCADE)
- `company_id` (UUID FK -> `companies.id` ON DELETE SET NULL, indexed)
- `source_filename` (VARCHAR(512) NOT NULL)
- `row_number` (INT NOT NULL)
- `record_hash` (VARCHAR(64) indexed)
- `raw_payload` (JSONB NOT NULL — lossless original dictionary of all 37+ columns)
- `mapped_fields` (JSONB NOT NULL — canonical field extraction prior to normalization)
- `created_at` (TIMESTAMPTZ)

## 3. Core Normalized Entities
### `companies`
- `id` (UUID PK)
- `canonical_name` (VARCHAR(512) NOT NULL, indexed)
- `normalized_name` (VARCHAR(512) NOT NULL, indexed)
- `primary_domain` (VARCHAR(255), indexed)
- `website_url` (TEXT)
- `website_status` (VARCHAR(32): `unknown`, `missing`, `reachable`, `unreachable`, `redirected`)
- `has_https` (BOOLEAN)
- `primary_phone_e164` (VARCHAR(32), indexed)
- `primary_phone_raw` (VARCHAR(128))
- `primary_email` (VARCHAR(320), indexed)
- `address_line` (TEXT)
- `normalized_address` (TEXT)
- `city` (VARCHAR(128), indexed)
- `state` (VARCHAR(128))
- `postal_code` (VARCHAR(32))
- `country_code` (VARCHAR(8), indexed)
- `latitude` (DOUBLE PRECISION)
- `longitude` (DOUBLE PRECISION)
- `place_id` (VARCHAR(255), indexed)
- `cid` (VARCHAR(64), indexed)
- `data_id` (VARCHAR(128))
- `plus_code` (VARCHAR(64))
- `google_maps_url` (TEXT)
- `timezone` (VARCHAR(64))
- `price_range` (VARCHAR(32))
- `review_count` (INT)
- `review_rating` (DOUBLE PRECISION)
- `reviews_per_rating` (JSONB)
- `open_hours` (JSONB)
- `owner_info` (JSONB)
- `descriptions` (TEXT)
- `lead_score` (INT DEFAULT 0, indexed)
- `score_breakdown` (JSONB)
- `ai_summary` (TEXT)
- `ai_analysis` (JSONB)
- `overall_confidence` (VARCHAR(16): `High`, `Medium`, `Low`)
- `processing_status` (VARCHAR(32): `imported`, `queued`, `scanning`, `enriched`, `failed`, `needs_review`)
- `merged_into_id` (UUID FK -> `companies.id` NULLABLE, indexed)
- `last_checked_at` (TIMESTAMPTZ)
- `created_at`, `updated_at`

### `categories` & `company_categories`
- `categories`: `id` (UUID PK), `name` (VARCHAR(255)), `slug` (VARCHAR(255) UNIQUE)
- `company_categories`: `company_id` (UUID FK), `category_id` (UUID FK), `is_primary` (BOOLEAN), PK `(company_id, category_id)`

### `company_attributes`
Supports arbitrary custom fields & normalized extra attributes:
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE)
- `key` (VARCHAR(128) NOT NULL)
- `value` (JSONB)
- `source` (VARCHAR(64))
- `is_custom_field` (BOOLEAN DEFAULT FALSE)
- `updated_at`

### `dedup_candidates`
Tracks medium-confidence merge suggestions (e.g., phone-only matches) for manual review:
- `id` (UUID PK)
- `company_a_id` (UUID FK -> `companies.id` ON DELETE CASCADE)
- `company_b_id` (UUID FK -> `companies.id` ON DELETE CASCADE)
- `confidence` (VARCHAR(16): `Medium`, `Low`)
- `match_reasons` (JSONB: `["phone_exact"]`)
- `status` (VARCHAR(32): `pending`, `approved`, `rejected`)
- `reviewed_by` (UUID FK -> `users.id` NULLABLE)
- `created_at`, `reviewed_at`

## 4. Enriched Contacts, Provenance & Logs
### `contacts`
Stores phones and emails (never duplicated per company + contact_type + normalized_value):
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `contact_type` (VARCHAR(16): `email`, `phone`)
- `role` (VARCHAR(32): `general`, `sales`, `support`, `personal`, `primary`, `additional`)
- `value_raw` (TEXT NOT NULL)
- `value_normalized` (VARCHAR(320) NOT NULL, indexed)
- `country_code` (VARCHAR(8))
- `is_primary` (BOOLEAN DEFAULT FALSE)
- `is_from_import` (BOOLEAN DEFAULT FALSE)
- `status` (VARCHAR(32): `Verified`, `Discovered`, `Unverified`, `Unavailable`, `Rejected`)
- `confidence` (VARCHAR(16): `High`, `Medium`, `Low`)
- `discovered_at`, `last_checked_at`, `updated_at`
- Unique constraint: `(company_id, contact_type, value_normalized)`

### `social_profiles`
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `platform` (VARCHAR(32): `instagram`, `facebook`, `linkedin`, `tiktok`, `pinterest`, `youtube`, `x`, `other`)
- `handle` (VARCHAR(255))
- `url` (TEXT NOT NULL)
- `url_normalized` (VARCHAR(512) NOT NULL)
- `is_official` (BOOLEAN)
- `status` (VARCHAR(32): `Verified`, `Discovered`, `Unverified`, `Unavailable`, `Rejected`)
- `confidence` (VARCHAR(16): `High`, `Medium`, `Low`)
- `discovered_at`, `last_checked_at`
- Unique constraint: `(company_id, platform, url_normalized)`

### `messaging_accounts`
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `platform` (VARCHAR(32): `telegram`, `whatsapp`, `viber`)
- `public_link` (TEXT NOT NULL)
- `link_normalized` (VARCHAR(512) NOT NULL)
- `identifier` (VARCHAR(255) — e.g. `@username` or channel slug)
- `status` (VARCHAR(48): `Public Link Found`, `Link Available`, `Not Found`, `Unable to Verify`, `Manual Verification Required`)
- `confidence` (VARCHAR(16): `High`, `Medium`, `Low`)
- `discovered_at`, `last_checked_at`
- Unique constraint: `(company_id, platform, link_normalized)`

### `contact_sources`
Unified provenance records linking any contact/social/messenger/website fact to its evidence:
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `entity_type` (VARCHAR(32): `website`, `contact`, `social_profile`, `messaging_account`)
- `entity_id` (UUID NOT NULL, indexed)
- `source_type` (VARCHAR(64): `import_csv`, `website_scan`, `search_api`, `social_profile`, `manual`)
- `source_url` (TEXT)
- `evidence_snippet` (TEXT)
- `discovered_at` (TIMESTAMPTZ)

### `verification_logs`
Immutable history of status/confidence checks and manual edits:
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `entity_type` (VARCHAR(32))
- `entity_id` (UUID)
- `action` (VARCHAR(64): `created`, `rechecked`, `status_changed`, `manual_confirm`, `manual_reject`, `manual_edit`, `merged`)
- `previous_value` (JSONB)
- `new_value` (JSONB)
- `actor` (VARCHAR(128): `system:scanner`, `system:validator`, `user:<email>`)
- `notes` (TEXT)
- `created_at` (TIMESTAMPTZ)

## 5. Scanning, Search, Safety & Compliance
### `website_scans`
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `url_scanned` (TEXT NOT NULL)
- `final_url` (TEXT)
- `http_status` (INT)
- `is_reachable` (BOOLEAN)
- `uses_https` (BOOLEAN)
- `redirect_chain` (JSONB)
- `cross_domain_redirect` (BOOLEAN DEFAULT FALSE)
- `robots_allowed` (BOOLEAN)
- `has_contact_page` (BOOLEAN DEFAULT FALSE)
- `has_about_page` (BOOLEAN DEFAULT FALSE)
- `has_services_page` (BOOLEAN DEFAULT FALSE)
- `has_contact_form` (BOOLEAN DEFAULT FALSE)
- `appears_outdated` (BOOLEAN DEFAULT FALSE)
- `page_title` (TEXT)
- `meta_description` (TEXT)
- `tech_hints` (JSONB)
- `pages_crawled` (JSONB)
- `extracted_summary` (JSONB)
- `error_message` (TEXT)
- `scanned_at` (TIMESTAMPTZ)

### `search_jobs`
- `id` (UUID PK)
- `user_id` (UUID FK -> `users.id`)
- `job_type` (VARCHAR(32): `deep_scan`, `refresh_scan`, `quick_scan`, `manual_scan`, `bulk_scan`)
- `status` (VARCHAR(32): `queued`, `running`, `paused`, `completed`, `cancelled`, `failed`)
- `celery_task_id` (VARCHAR(255))
- `total_items` (INT DEFAULT 0)
- `processed_items` (INT DEFAULT 0)
- `succeeded_items` (INT DEFAULT 0)
- `failed_items` (INT DEFAULT 0)
- `skipped_items` (INT DEFAULT 0)
- `options` (JSONB)
- `last_error` (TEXT)
- `started_at`, `paused_at`, `completed_at`, `created_at`

### `search_job_items`
Per-company idempotency & partial-save state inside a job:
- `id` (UUID PK)
- `job_id` (UUID FK -> `search_jobs.id` ON DELETE CASCADE, indexed)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `status` (VARCHAR(32): `pending`, `running`, `completed`, `failed`, `skipped`)
- `attempts` (INT DEFAULT 0)
- `last_error` (TEXT)
- `started_at`, `completed_at`
- Unique constraint: `(job_id, company_id)`

### `search_results`
Cached & auditable external search responses:
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE, indexed)
- `job_id` (UUID FK -> `search_jobs.id` ON DELETE SET NULL)
- `provider` (VARCHAR(64) NOT NULL)
- `query` (TEXT NOT NULL)
- `query_purpose` (VARCHAR(64): `official_website`, `social_profile`, `public_contacts`)
- `results_payload` (JSONB NOT NULL)
- `selected_url` (TEXT)
- `created_at` (TIMESTAMPTZ)

### `api_integrations`
Server-side only integration configs (API keys encrypted via Fernet):
- `id` (UUID PK)
- `provider_key` (VARCHAR(64) UNIQUE NOT NULL)
- `category` (VARCHAR(32): `search`, `ai`, `messaging`)
- `display_name` (VARCHAR(128))
- `is_enabled` (BOOLEAN DEFAULT FALSE)
- `status` (VARCHAR(32): `not_configured`, `active`, `paused_auth_error`, `budget_exhausted`, `rate_limited`)
- `encrypted_api_key` (TEXT)
- `config_json` (JSONB — model name, webhook secret hash, bot username, non-secret settings)
- `rate_limit_rpm` (INT DEFAULT 30)
- `daily_request_limit` (INT DEFAULT 1000)
- `monthly_budget_usd` (NUMERIC(10, 2) DEFAULT 25.00)
- `last_error` (TEXT)
- `updated_at`

### `api_usage_logs`
- `id` (BIGSERIAL PK)
- `provider_key` (VARCHAR(64) NOT NULL, indexed)
- `operation` (VARCHAR(128))
- `status_code` (INT)
- `success` (BOOLEAN)
- `latency_ms` (INT)
- `estimated_cost_usd` (NUMERIC(10, 6) DEFAULT 0)
- `cached` (BOOLEAN DEFAULT FALSE)
- `error_message` (TEXT)
- `created_at` (TIMESTAMPTZ, indexed)

### `consent_records`
- `id` (UUID PK)
- `company_id` (UUID FK -> `companies.id` ON DELETE CASCADE)
- `channel` (VARCHAR(32): `email`, `whatsapp`, `telegram`, `viber`)
- `identifier` (VARCHAR(320) NOT NULL)
- `consent_status` (VARCHAR(32): `opted_in`, `opted_out`, `pending`)
- `source` (VARCHAR(128))
- `recorded_at` (TIMESTAMPTZ)

### `suppression_list`
- `id` (UUID PK)
- `channel` (VARCHAR(32): `email`, `phone`, `whatsapp`, `telegram`, `viber`, `domain`)
- `value_normalized` (VARCHAR(320) NOT NULL)
- `reason` (TEXT)
- `created_at` (TIMESTAMPTZ)
- Unique constraint: `(channel, value_normalized)`

### `app_settings`, `saved_filters`, `export_presets`
- `app_settings`: `key` (PK), `value` (JSONB), `updated_at` (stores configurable Lead Score weights, scanner limits, retention settings).
- `saved_filters`: `id` (UUID PK), `user_id` (FK), `name`, `filter_payload` (JSONB), `created_at`.
- `export_presets`: `id` (UUID PK), `user_id` (FK), `name`, `format`, `options` (JSONB), `created_at`.
