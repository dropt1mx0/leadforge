# LeadForge

**LeadForge** is a full-stack B2B lead import, normalization, deduplication, public-information enrichment, contact verification, and lead intelligence platform.

## Core Guarantees
- **Lossless Original Data**: All 37 Google Maps/scraper canonical columns plus arbitrary extra columns are stored verbatim in PostgreSQL JSONB (`raw_import_records`) and never overwritten.
- **Strict Provenance & Confidence**: Every discovered website, email, phone, social profile, and public messenger link records its `source_type`, `source_url`, `discovered_at`, `last_checked_at`, `status` (`Verified`, `Discovered`, `Unverified`, `Unavailable`, `Rejected`), and `confidence` (`High`, `Medium`, `Low`).
- **Safe Deduplication**: High-confidence rules (`place_id`, `cid`, domain, social profile, name+address) merge automatically while preserving every raw source record; phone-only collisions are NEVER auto-merged and instead surface in the manual Deduplication review queue.
- **SSRF-Protected Website Scanner**: Validates schemes (`http`/`https`), blocks private/loopback/link-local/CGNAT/cloud-metadata IP ranges before connecting, manually re-validates every redirect hop, enforces body/timeout caps, and honors `robots.txt`.
- **Messaging Compliance**: Discovers published public links (`t.me/...`, `wa.me/...`, `invite.viber.com/...`) without bulk personal phone number probing, and includes official Bot/Cloud API webhooks with `consent_records` and `suppression_list`.
- **API Safety Manager**: Per-provider RPM limits, daily request caps, monthly USD budgets, `HTTP 429 Retry-After` backoff, `HTTP 401/403` circuit breaking, and encrypted server-side API keys (Fernet).

## Architecture & Documentation
- [PROJECT_ARCHITECTURE.md](file:///home/dropt1m/leadforge/PROJECT_ARCHITECTURE.md)
- [DATABASE_SCHEMA.md](file:///home/dropt1m/leadforge/DATABASE_SCHEMA.md)
- [API_INTEGRATIONS.md](file:///home/dropt1m/leadforge/API_INTEGRATIONS.md)
- [IMPLEMENTATION_PLAN.md](file:///home/dropt1m/leadforge/IMPLEMENTATION_PLAN.md)
- [IMPLEMENTATION_STATUS.md](file:///home/dropt1m/leadforge/IMPLEMENTATION_STATUS.md)

## Quick Start (Docker Compose)
1. Copy environment variables:
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and set a strong `APP_SECRET_KEY`, optional `BOOTSTRAP_ADMIN_EMAIL`/`BOOTSTRAP_ADMIN_PASSWORD`, and any search/AI keys (`BRAVE_SEARCH_API_KEY`, `OPENAI_API_KEY`, etc.). API keys can also be configured later in **Settings -> Integrations**.
2. Launch PostgreSQL, Valkey, FastAPI backend, Celery worker, and Next.js frontend:
   ```bash
   docker compose up -d --build
   ```
3. Open the UI at `http://localhost:3000` (API docs at `http://localhost:8000/docs`).

## Local Development (Without Full Containers)
1. Start backing services:
   ```bash
   docker compose up -d postgres valkey
   ```
2. Backend & Celery worker:
   ```bash
   cd backend
   uv venv --python 3.13
   uv pip install -e ".[dev]"
   .venv/bin/alembic upgrade head
   .venv/bin/uvicorn app.main:app --reload --port 8000
   ```
   In another terminal:
   ```bash
   cd backend
   .venv/bin/celery -A app.workers.celery_app:celery_app worker --loglevel=info --queues=scans,maintenance
   ```
3. Frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Running Tests
```bash
cd backend
.venv/bin/pytest -v
.venv/bin/ruff check app
```

## Deployment (Render)
Use the provided [render.yaml](file:///home/dropt1m/leadforge/render.yaml) Blueprint to provision the managed PostgreSQL database, Valkey instance, FastAPI web service, Celery worker service, and Next.js frontend service.
