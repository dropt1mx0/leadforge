# LeadForge — Project Architecture

## 1. Overview
LeadForge is a production-oriented B2B lead import, deduplication, public-information enrichment, verification, and intelligence platform. It preserves raw imported source rows losslessly in PostgreSQL JSONB while building normalized company entities, enriched contacts with source provenance and confidence scoring, and configurable lead intelligence.

## 2. Core Data Guarantees
Every piece of business information is strictly separated into three immutable/layered tiers:
1. **Original Data (`raw_import_records`)**: Raw CSV/XLSX row payload stored verbatim in JSONB (all 37 canonical Google Maps/scraper fields plus any arbitrary extra columns). Never overwritten by normalization or enrichment.
2. **Normalized Data (`companies`, `company_categories`)**: Standardized company names, E.164 phone numbers, canonical domains/URLs (stripping UTM tracking parameters), parsed addresses, ISO countries, and normalized categories.
3. **Enriched Data (`contacts`, `social_profiles`, `messaging_accounts`, `website_scans`, `contact_sources`)**: Discovered public websites, role-classified emails, additional phones, social media profiles, public messenger links, and verification evidence—each bound to a source, source URL, discovery timestamp, last-checked timestamp, status, and confidence level.

## 3. System Boundaries
```
+-----------------------+       HTTPS / REST JSON        +------------------------+
|   Next.js Frontend    | <----------------------------> |   FastAPI Backend API  |
|  (App Router, TS,     |                                |  (Pydantic v2, Auth,   |
|   Tailwind Graphite)  |                                |   Services, Exporters) |
+-----------------------+                                +-----------+------------+
                                                                     |
                        +--------------------------------------------+-----------------------------------+
                        |                                            |                                   |
                        v                                            v                                   v
             +----------+-----------+                     +----------+-----------+            +----------+-----------+
             |     PostgreSQL 16    |                     |   Valkey / Redis 8   |            |    Celery Workers    |
             |  (JSONB raw records, | <-----------------> |  (Broker, Rate Limit | <--------> |  (Deep/Quick/Refresh |
             |   normalized &       |                     |   Buckets, Cache)    |            |   Scans, Retries,    |
             |   enriched tables)   |                     |                      |            |   Partial Saves)     |
             +----------------------+                     +----------------------+            +----------+-----------+
                                                                                                         |
                                                                                +------------------------+-----------------------+
                                                                                |                        |                       |
                                                                                v                        v                       v
                                                                      +---------+--------+    +----------+---------+   +---------+--------+
                                                                      |  Search Provider |    |  SSRF-Safe HTTP    |   |   AI Provider    |
                                                                      | (Brave / Pluggable)   |  Website Scanner   |   | (OpenAI/Anthropic|
                                                                      +------------------+    +--------------------+   | /Gemini/Fallback)|
                                                                                                                       +------------------+
```

## 4. Backend Modular Structure (`backend/app/`)
- `core/` — Configuration (`pydantic-settings`), JWT auth, Argon2/PBKDF2 password hashing, Fernet encryption for server-side API keys, structured logging, rate limit dependencies.
- `db/` — SQLAlchemy 2.0 async/sync engines, declarative models, Alembic migrations, repository helpers.
- `schemas/` — Strict Pydantic v2 request/response contracts.
- `api/v1/` — Thin HTTP routers: `auth`, `dashboard`, `imports`, `companies` (leads), `dedup`, `jobs` (processing), `exports`, `settings`, `integrations`, `webhooks` (Telegram/WhatsApp/Viber official bot endpoints).
- `services/` — Isolated business logic modules:
  1. `import_engine.py` — Multi-file CSV/XLSX streaming parser, BOM handling, encoding detection, English/Russian auto-column mapper for 37+ fields, preview & commit.
  2. `normalizer.py` — Phone (E.164 via `phonenumbers`), email, domain/URL (UTM stripping, social-URL detection), address/country, name, category normalization.
  3. `deduplicator.py` — Multi-signal matching (`place_id`, `cid`, domain, social profile, name+address, phone-only -> medium-confidence review queue) + manual merge.
  4. `api_safety.py` — Central API Safety Manager: per-provider rate limits, request & USD budget caps, exponential backoff, `HTTP 429 Retry-After`, auth-error circuit breaker, caching, audit logging.
  5. `search/` — Pluggable `SearchProvider` ABC (`BraveSearchProvider`, `SerperSearchProvider`, `TavilySearchProvider`) + query builder + company-match scorer.
  6. `scanner/` — SSRF-guarded HTTP fetcher (DNS resolution + IP range blocking + manual redirect hop re-validation + `robots.txt` parser) & HTML extractor (`BeautifulSoup` + `lxml`) for Contact/About/Services pages, forms, emails, phones, social links, messenger links.
  7. `discovery/` — Official social & public messenger link discovery (`Instagram`, `Facebook`, `LinkedIn`, `TikTok`, `Pinterest`, `YouTube`, `X`, `Telegram`, `WhatsApp`, `Viber`) without bulk personal number probing.
  8. `validator.py` — Format + reachability + company-match validator, confidence & status engine, non-duplicating upsert, `verification_logs` & `change_history` recorder.
  9. `intelligence.py` — Configurable 0–100 Lead Score calculator, website/online-presence analyzer, pluggable `AIProvider` summary/recommendation generator with hallucination guard.
  10. `exporter.py` — CSV/XLSX/JSON streaming exporter supporting normalized + original 37+ fields + provenance columns + Export Presets.
- `workers/` — Celery app, queues (`scans`, `maintenance`), idempotent per-company task execution with partial commits, pause/resume/cancel state checks, retry & backoff.

## 5. Security Architecture
- **SSRF Protection**: Every outbound scanner HTTP request validates scheme (`http`/`https`), blocks private/loopback/link-local/cloud-metadata IPv4/IPv6 ranges before TCP connection, disables automatic redirects and re-validates every redirect target IP, caps body size and timeout, and checks `robots.txt`.
- **Secrets Isolation**: All external API keys are encrypted at rest via `APP_SECRET_KEY` (Fernet) in `api_integrations` and never returned unmasked to the frontend.
- **SQLi / XSS / Upload Hardening**: Parameterized ORM queries, allowlisted dynamic sorting, MIME/extension/size validation on uploads, React auto-escaping, and URL scheme filtering (`http://`/`https://` only) on UI links.
- **Messaging API Compliance**: Official Bot/Cloud API integrations only (`Telegram Bot API`, `WhatsApp Cloud API`, `Viber Bot API`), explicit `consent_records` and `suppression_list`, zero MTProto/contact-sync/arbitrary-number-checking.

## 6. Architecture Decisions
1. **Sync SQLAlchemy + psycopg3 inside Celery & FastAPI sync/threadpool**: Ensures shared ORM models, transactional partial saves in Celery workers, and Alembic compatibility without event-loop mismatch bugs. FastAPI async endpoints use clean dependency injection or `run_in_threadpool` where CPU/IO-bound parsing occurs.
2. **Valkey (`valkey/valkey:8-alpine`)**: Drop-in Redis-compatible broker, rate-limiter, and result store with zero licensing ambiguity.
3. **Server-backed JWT + Bootstrap Admin**: All workspace endpoints require authentication; `.env` optionally configures bootstrap admin creation on startup, and registration/login are available directly in the UI.
