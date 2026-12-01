# LeadForge — External API Integrations & Safety Rules

## 1. Pluggable Provider Interfaces
Business logic NEVER talks directly to vendor SDKs or hardcoded HTTP endpoints. Every external integration goes through two layers:
1. **Provider Interface** (`SearchProvider`, `AIProvider`, `MessengerChannel`)
2. **API Safety Manager** (`APISafetyManager`)

## 2. API Safety Manager Guarantees
Before every external request:
- Checks `api_integrations.status` (skips cleanly if `not_configured`, `paused_auth_error`, or `budget_exhausted`).
- Enforces **Rate Limits** (per-provider RPM using Redis sliding-window / atomic counter with in-process fallback).
- Enforces **Budget Caps** (daily request count & monthly estimated USD cap aggregated from `api_usage_logs`).
- Checks **Response Cache** (Redis / `search_results` TTL cache for repeated queries).
During execution:
- Enforces strict **Timeouts** (connect + read).
- Handles **HTTP 429** by reading `Retry-After` (seconds or HTTP date) and backing off exponentially with jitter.
- Handles **HTTP 401 / 403** by setting `status = paused_auth_error` on the integration so invalid keys do not keep hammering external APIs.
- Logs every request in `api_usage_logs`.
- **Prohibited**: Proxy rotation, multi-account rotation, IP spoofing, or scraping behind auth walls.

## 3. Search Providers
| Provider Key | Protocol | Environment Variable | Notes |
|---|---|---|---|
| `brave_search` | Brave Web Search REST API (`api.search.brave.com/res/v1/web/search`) | `BRAVE_SEARCH_API_KEY` | Primary recommended search API (`X-Subscription-Token`) |
| `serper_search` | Serper Google Search API (`google.serper.dev/search`) | `SERPER_API_KEY` | Swappable drop-in search adapter |
| `tavily_search` | Tavily Search API (`api.tavily.com/search`) | `TAVILY_API_KEY` | Swappable drop-in search adapter |

If no search provider is configured, LeadForge explicitly marks search steps as `"Search provider not configured"` and continues executing **Website Scanner** + **Normalization** + **Lead Intelligence** on companies that already have a website or original data.

## 4. AI Providers
| Provider Key | Usage | Environment Variable | Notes |
|---|---|---|---|
| `openai_ai` | Structured company summary & gap analysis | `OPENAI_API_KEY` | JSON schema output + grounded verification |
| `anthropic_ai` | Structured company summary & gap analysis | `ANTHROPIC_API_KEY` | Messages API + grounded verification |
| `gemini_ai` | Structured company summary & gap analysis | `GEMINI_API_KEY` | `generateContent` REST API |

When no AI provider key is configured, LeadForge generates a clearly labeled **Deterministic Rule-Based Intelligence Summary** derived strictly from observed website scan signals and import metadata (zero fabricated claims).

## 5. Messaging Platform Safety (Official APIs Only)
### Telegram (`telegram_bot`)
- **Allowed**: Official Telegram Bot API (`https://api.telegram.org/bot<token>/...`) for application notifications (scan completed, job failures, `/status` commands, webhooks).
- **Forbidden**: MTProto personal client automation, bulk contact importing, or checking arbitrary phone numbers for Telegram accounts.
- **Discovery**: Only extracts public `t.me/...` links published on verified websites or public search snippets.

### WhatsApp (`whatsapp_cloud`)
- **Allowed**: Official WhatsApp Business Platform / Cloud API webhook receiver (`GET` challenge verification + `POST` incoming message/opt-in/opt-out recording into `consent_records` & `suppression_list`) and template message sending only when `consent_status == opted_in` and not suppressed.
- **Forbidden**: Bulk phone number probing to check WhatsApp registration.
- **Discovery**: Only extracts published `wa.me/...` and `api.whatsapp.com/...` links.

### Viber (`viber_bot`)
- **Allowed**: Official Viber Bot API webhook & opt-in subscriber communication respecting `consent_records` and `suppression_list`.
- **Forbidden**: Bulk account existence checks by phone number.
- **Discovery**: Only extracts published `invite.viber.com/...` / `chats.viber.com/...` / `viber://` links.

## 6. Legal & Compliance Notes
- Imported datasets (such as Google Maps exports) remain governed by the user's source platform license and applicable data protection regulations. LeadForge preserves provenance and provides `consent_records` and `suppression_list` so teams can honor opt-outs and compliance boundaries.
