<p align="center">
  <img src="./docs/banner.svg" alt="LeadForge — B2B Lead Import, Deduplication, Enrichment & Intelligence" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20TypeScript-0B0D10?style=flat-square&logo=nextdotjs&logoColor=white&labelColor=161A22" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12%2B-0B0D10?style=flat-square&logo=fastapi&logoColor=F97316&labelColor=161A22" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Database-PostgreSQL%2016%20JSONB-0B0D10?style=flat-square&logo=postgresql&logoColor=38BDF8&labelColor=161A22" alt="PostgreSQL 16" />
  <img src="https://img.shields.io/badge/Queue-Celery%20%2B%20Valkey-0B0D10?style=flat-square&logo=celery&logoColor=10B981&labelColor=161A22" alt="Celery + Valkey" />
  <img src="https://img.shields.io/badge/Deploy-Docker%20%7C%20Render-0B0D10?style=flat-square&logo=docker&logoColor=38BDF8&labelColor=161A22" alt="Docker" />
</p>

**LeadForge** is a full-stack B2B lead ingestion, deduplication, public-information enrichment, contact verification, and lead intelligence platform. It turns raw multi-source CSV/XLSX exports (such as Google Maps scraper tables) into a structured, auditable, export-ready company database without ever losing or overwriting original source data.

---

## Core Design Principles

1. **Three-Tier Data Separation** — Strictly separates **Original Data** (`raw_import_records` JSONB), **Normalized Data** (`companies`), and **Enriched Data** (`contacts`, `social_profiles`, `messaging_accounts`, `website_scans`). Raw imported rows are immutable.
2. **Zero Silent Data Loss** — Preserves all 37 canonical Google Maps/scraper fields plus arbitrary extra columns across multi-file CSV (UTF-8 BOM / UTF-8 / CP1251) and XLSX imports.
3. **Full Contact Provenance** — Every email, phone, social profile, and public messenger link records `source_type`, `source_url`, `evidence_snippet`, `discovered_at`, `last_checked_at`, `status`, and `confidence` (`High` / `Medium` / `Low`).
4. **No Hallucinations or Fake Validation** — Valid phone/email syntax never auto-promotes a contact to `Verified`. Unconfigured Search/AI APIs are surfaced transparently rather than mocked, and AI summaries are post-filtered against grounded URLs/emails.
5. **Safe Deduplication** — Automatically merges high-confidence matches (`place_id`, `cid`, clean domain, social handle, name + address), while routing **phone-only collisions** to a manual review queue rather than blindly merging unrelated businesses.

---

## System Architecture

```mermaid
flowchart LR
    UI["Next.js 15 UI<br/>(Dark Graphite + Orange)"] -->|"/backend/api/v1/*"| API["FastAPI REST API<br/>(JWT Auth + Pydantic v2)"]
    API <--> DB[("PostgreSQL 16<br/>JSONB + Normalized Entities")]
    API -->|"Queue Scan Jobs"| Broker[("Valkey / Redis<br/>Broker & Rate Limits")]
    Broker <--> Worker["Celery Workers<br/>(Partial Saves & Retries)"]
    Worker <--> DB
    Worker -->|"APISafetyManager"| Search["Search Providers<br/>(Brave / Serper / Tavily)"]
    Worker -->|"SSRF Guard + robots.txt"| Web["Website Scanner<br/>(Contact/About/Services)"]
    Worker -->|"APISafetyManager + Grounding"| AI["AI Providers<br/>(OpenAI / Anthropic / Gemini)"]
```

---

## Key Capabilities

| Module | Capabilities |
|---|---|
| **Import Engine** | Multi-file `.csv` & `.xlsx` staging preview, auto-detection of English & Russian headers (37+ fields), manual column mapping override, batch metrics & error tracking |
| **Normalizer & Dedup** | E.164 phone parsing (`phonenumbers`), email role tagging (`general`, `sales`, `support`, `personal`), UTM stripping, social-in-website separation, high/medium/manual company merging |
| **Search & Website Scanner** | Pluggable `SearchProvider` interface, SSRF-hardened fetcher, `robots.txt` compliance, HTTPS/redirect tracking, Contact/About/Services & form detection, contact & link extraction |
| **Social & Messengers** | Official business page discovery across Instagram, Facebook, LinkedIn, TikTok, Pinterest, YouTube, X/Twitter, plus public Telegram/WhatsApp/Viber link extraction (`Public Link Found`) |
| **Lead Intelligence** | Configurable `0–100` Lead Score with transparent signal breakdown + pluggable LLM analysis with deterministic rule-based fallback |
| **Background Queue** | `deep_scan`, `quick_scan`, `refresh_scan`, `manual_scan`, `bulk_scan` with per-company partial commits, **Pause / Resume / Retry Failed / Cancel** |
| **API Safety Manager** | Fernet-encrypted server-side keys, per-provider RPM limits, daily request & monthly USD caps, `HTTP 429 Retry-After` backoff, `401/403` auth circuit breaker |
| **Export Engine** | Filtered **CSV**, **XLSX**, and **JSON** downloads with toggles for Normalized fields, Original 37+ columns, Provenance/Confidence/Score columns, and saved Export Presets |

---

## Security & Messaging Compliance

- **SSRF Protection**: Every scanner HTTP request and every redirect hop (`follow_redirects=False`) validates schemes (`http`/`https` only), restricts ports (`80`/`443`), resolves DNS, and blocks private, loopback, link-local, CGNAT, and cloud metadata IPs (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`).
- **Messaging Compliance**: Strictly extracts publicly published messenger links (`t.me/...`, `wa.me/...`, `invite.viber.com/...`). Never performs MTProto automation, contact-list syncing, or bulk arbitrary phone existence checks. Includes official webhooks (`Telegram`, `WhatsApp Cloud API`, `Viber`) backing `consent_records` and `suppression_list`.
- **Web Hardening**: Server-side encrypted credentials (`APP_SECRET_KEY`), parameterized SQLAlchemy queries, allowlisted sort columns, CSV formula-injection escaping, upload size/extension validation, and `http`/`https` link sanitization in React.

---

## Quick Start (Docker Compose)

1. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Update `APP_SECRET_KEY` and (optionally) `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` plus any Search/AI keys (`BRAVE_SEARCH_API_KEY`, `OPENAI_API_KEY`, etc.). API keys can also be configured later inside **Settings → Integrations**.

2. **Start all 5 services (`postgres`, `valkey`, `backend`, `worker`, `frontend`):**
   ```bash
   docker compose up -d --build
   ```

3. **Open LeadForge:**
   - **Web UI:** `http://localhost:3000`
   - **FastAPI Docs:** `http://localhost:8000/docs`
   - **Health Check:** `http://localhost:8000/health`

---

## Local Development

<details>
<summary>Run Backend, Celery Worker &amp; Frontend natively (with Postgres &amp; Valkey in Docker)</summary>

1. **Start PostgreSQL 16 and Valkey 8:**
   ```bash
   docker compose up -d postgres valkey
   ```

2. **Start the FastAPI backend:**
   ```bash
   cd backend
   uv venv --python 3.13
   uv pip install -e ".[dev]"
   .venv/bin/alembic upgrade head
   .venv/bin/uvicorn app.main:app --reload --port 8000
   ```

3. **Start the Celery background worker:**
   ```bash
   cd backend
   .venv/bin/celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=scans,maintenance --concurrency=4
   ```

4. **Start the Next.js frontend:**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

</details>

---

## Verification & Testing

```bash
# Backend unit & integration tests + lint
cd backend
.venv/bin/ruff check app
.venv/bin/pytest -v

# Frontend TypeScript check & production build
cd ../frontend
npx tsc --noEmit
npm run build
```

---

## Deployment (Render)

LeadForge includes a production-ready [render.yaml](./render.yaml) Blueprint provisioning:
- Managed PostgreSQL database (`leadforge-db`)
- Managed Valkey key-value store (`leadforge-valkey`)
- FastAPI web service (`leadforge-backend`)
- Celery worker service (`leadforge-worker`)
- Next.js standalone web service (`leadforge-frontend`)

---

## Project Documentation

| Document | Description |
|---|---|
| [PROJECT_ARCHITECTURE.md](./PROJECT_ARCHITECTURE.md) | System boundaries, module layout & architecture decisions |
| [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) | Full 20-table relational + JSONB schema |
| [API_INTEGRATIONS.md](./API_INTEGRATIONS.md) | Provider interfaces, safety limits & compliance rules |
| [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) | Phased engineering plan & verification gates |
| [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) | Completed modules & verification log |
