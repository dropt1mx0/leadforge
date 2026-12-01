# LeadForge — Implementation Plan

## Phase Breakdown & Verification Gates

### Phase 1 — Foundation
- Initialize repository structure (`backend/`, `frontend/`, `docs/`), `.env.example`, `docker-compose.yml`, `render.yaml`.
- Implement FastAPI application skeleton, configuration (`pydantic-settings`), structured logging, security utilities (JWT, password hashing, Fernet encryption).
- Implement full SQLAlchemy 2.0 database models & Alembic initial migration (`0001_initial`).
- Implement `auth` API routes (`/api/v1/auth/register`, `/login`, `/me`, `/bootstrap-status`) and user isolation/access control.
- **Gate**: PostgreSQL + Valkey containers start, Alembic migrates cleanly, `/health` and auth endpoints pass pytest.

### Phase 2 — Import Engine
- Implement CSV (UTF-8 BOM, UTF-8, CP1251 detection) and XLSX (`openpyxl`) parsers with multi-file support, upload size/MIME validation.
- Implement auto-column mapper covering all 37 canonical fields (English & Russian headers + aliases) and arbitrary extra columns.
- Implement `/api/v1/imports/preview` (header mapping + sample preview) and `/api/v1/imports/commit` (batch creation + lossless `raw_import_records` JSONB storage).
- **Gate**: Tested against real `/home/dropt1m/gmapsdata/*.csv` (37 fields) and `/home/dropt1m/Загрузки/roofing_business_leads_clean.csv` (Russian headers + BOM) plus extra unknown columns without data loss.

### Phase 3 — Normalization & Deduplication
- Implement `normalizer.py`: E.164 phone parsing via `phonenumbers`, email normalization, URL/domain cleaning (UTM stripping, social URL separation), address/country parsing, company name & category normalization.
- Implement `deduplicator.py`: high-confidence auto-merge (`place_id`, `cid`, clean domain, social handle, name+address), phone-only protection (never auto-merge solely on phone -> creates medium-confidence `dedup_candidates`), manual merge, and full raw-record lineage.
- **Gate**: Overlapping CSV imports deduplicate accurately without merging phone-only collisions automatically; unit & integration tests pass.

### Phase 4 — Search Engine
- Implement `SearchProvider` ABC and concrete adapters (`BraveSearchProvider`, `SerperSearchProvider`, `TavilySearchProvider`) wired through `API Safety Manager`.
- Implement query builder (company name + city + category + phone) and candidate domain relevance scorer.
- Persist queries and hits in `search_results` with explicit `"not configured"` reporting when no API key exists.
- **Gate**: Mocked HTTP provider tests + missing-key graceful behavior pass.

### Phase 5 — Website Scanner
- Implement `ssrf.py` (IPv4/IPv6 CIDR blocking, DNS check, manual redirect validation, timeout/size limits) + `robots.txt` checker.
- Implement `website_scanner.py`: reachability, HTTPS check, redirect tracking, internal page discovery (`Contact`, `About`, `Services`), form detection, CMS/outdated heuristics, email extraction (with role classification), phone extraction, social & messenger link extraction.
- **Gate**: SSRF tests (localhost, `127.0.0.1`, `169.254.169.254`, private RFC1918, redirect-to-localhost) all blocked; HTML extraction tests pass.

### Phase 6 — Social & Messenger Discovery
- Implement `SocialDiscovery` across Instagram, Facebook, LinkedIn, TikTok, Pinterest, YouTube, X/Twitter.
- Implement `MessengerDiscovery` for public links (`Telegram` `t.me/...`, `WhatsApp` `wa.me/...`/`api.whatsapp.com/...`, `Viber` `invite.viber.com/...`).
- Enforce messenger statuses (`Public Link Found`, `Link Available`, `Not Found`, `Unable to Verify`, `Manual Verification Required`) and official Bot/Cloud webhook stubs/endpoints without bulk phone probing.
- **Gate**: Unit tests verify official-vs-unrelated scoring and strict prohibition of phone probing.

### Phase 7 — Contact Validation
- Implement `validator.py`: syntax + URL reachability + company-match cross-check -> `Verified`, `Discovered`, `Unverified`, `Unavailable`, `Rejected` and `High`/`Medium`/`Low` confidence.
- Implement idempotent contact/social/messenger upsert (no duplicates on re-scan) with `contact_sources`, `verification_logs`, and `change_history`.
- **Gate**: Re-scan tests verify zero duplicate contacts and preserved audit trail.

### Phase 8 — Lead Intelligence
- Implement configurable 0–100 `LeadScore` engine with transparent signal breakdown and non-financial disclaimer.
- Implement `AIProvider` abstraction (`OpenAI`, `Anthropic`, `Gemini`) + deterministic fallback explanation + grounded URL/contact hallucination filter.
- **Gate**: Scoring and AI fallback/validation tests pass.

### Phase 9 — Background Processing & API Safety Manager
- Implement `api_safety.py`: Redis/DB rate limiter, daily/monthly USD budget caps, `HTTP 429 Retry-After` handling, exponential backoff, auth circuit breaker, `api_usage_logs`.
- Implement Celery worker tasks (`deep_scan`, `quick_scan`, `refresh_scan`, `manual_scan`, `bulk_scan`) with per-company partial saves, idempotency, `Pause`, `Resume`, `Retry Failed`, `Cancel`.
- **Gate**: Worker execution, pause/resume/retry, partial save, and 429 backoff tests pass.

### Phase 10 — Export Engine & Next.js Frontend
- Implement CSV/XLSX/JSON exporter with filter parity, normalized + original field toggles, provenance columns, Export Presets, Saved Filters, Custom Fields.
- Build Next.js App Router UI in Dark Graphite + Orange Accent (`Dashboard`, `Imports`, `Leads`, `Lead Details`, `Deduplication`, `Processing`, `Settings / Integrations`, `Login`).
- **Gate**: Next.js `npm run build` succeeds cleanly with zero TypeScript errors.

### Phase 11 — End-to-End Verification & Deployment Readiness
- Run full backend pytest suite, frontend build & lint, Docker Compose full-stack boot, real CSV import + Deep Scan + Export + Playwright UI inspection.
- Verify `README.md`, `.env.example`, `docker-compose.yml`, `render.yaml`, and `IMPLEMENTATION_STATUS.md`.
