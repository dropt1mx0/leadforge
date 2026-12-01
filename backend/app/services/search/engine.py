from datetime import datetime, timedelta, timezone
import re
import uuid

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import AppSetting, Company, CompanyCategory, Category, SearchResult
from app.services.api_safety import (
    APISafetyManager,
    IntegrationAuthPausedError,
    IntegrationNotConfiguredError,
)
from app.services.normalizer import SHARED_DIRECTORY_DOMAINS, normalize_url_and_domain
from app.services.search.base import SearchHit, SearchProvider
from app.services.search.providers import SEARCH_PROVIDER_REGISTRY

AGGREGATOR_OR_DIRECTORY_DOMAINS = SHARED_DIRECTORY_DOMAINS | {
    "bbb.org",
    "angi.com",
    "homeadvisor.com",
    "thumbtack.com",
    "mapquest.com",
    "foursquare.com",
    "tripadvisor.com",
    "zoominfo.com",
    "dnb.com",
    "crunchbase.com",
    "manta.com",
    "opencorporates.com",
    "chamberofcommerce.com",
    "nextdoor.com",
    "apple.com",
    "wikipedia.org",
}


def resolve_search_provider(
    db: Session,
    safety: APISafetyManager,
    http_client: httpx.Client | None = None,
) -> SearchProvider | None:
    prefs = db.get(AppSetting, "provider_preferences")
    preferred = (prefs.value or {}).get("active_search_provider") if prefs else None
    candidates = [preferred] if preferred in SEARCH_PROVIDER_REGISTRY else []
    candidates.extend([k for k in SEARCH_PROVIDER_REGISTRY if k not in candidates])

    for key in candidates:
        try:
            _ = safety.get_api_key(key)
            cls = SEARCH_PROVIDER_REGISTRY[key]
            return cls(safety=safety, http_client=http_client)
        except (IntegrationNotConfiguredError, IntegrationAuthPausedError):
            continue
    return None


def build_official_website_query(company: Company, primary_category: str | None) -> str:
    parts = [f'"{company.canonical_name}"']
    if company.city:
        parts.append(f'"{company.city}"')
    elif company.address_line:
        parts.append(company.address_line.split(",")[0])
    if primary_category:
        parts.append(primary_category)
    if company.primary_phone_e164:
        parts.append(company.primary_phone_e164)
    return " ".join(parts)


def build_social_discovery_query(company: Company) -> str:
    loc = f'"{company.city}"' if company.city else ""
    return (
        f'"{company.canonical_name}" {loc} '
        "(site:instagram.com OR site:facebook.com OR site:linkedin.com OR "
        "site:tiktok.com OR site:youtube.com OR site:x.com OR site:pinterest.com OR site:t.me)"
    ).strip()


def score_official_website_candidate(hit: SearchHit, company: Company) -> tuple[float, list[str]]:
    norm_res = normalize_url_and_domain(hit.url)
    if not norm_res.clean_url or not norm_res.domain:
        return 0.0, ["invalid_url"]
    if norm_res.domain in AGGREGATOR_OR_DIRECTORY_DOMAINS or any(
        norm_res.domain.endswith(f".{d}") for d in AGGREGATOR_OR_DIRECTORY_DOMAINS
    ):
        return 0.0, ["directory_or_social_domain"]

    score = 0.0
    reasons: list[str] = []
    name_tokens = [t for t in re.findall(r"\w+", company.normalized_name.lower()) if len(t) >= 3]
    domain_text = norm_res.domain.replace("-", " ").replace(".", " ")
    title_snippet = f"{hit.title} {hit.snippet}".lower()

    domain_hits = sum(1 for tok in name_tokens if tok in norm_res.domain.lower())
    if name_tokens and domain_hits > 0:
        ratio = domain_hits / len(name_tokens)
        score += 0.45 * ratio
        reasons.append(f"domain_name_tokens:{domain_hits}/{len(name_tokens)}")
    elif any(tok in domain_text for tok in name_tokens):
        score += 0.25

    title_hits = sum(1 for tok in name_tokens if tok in title_snippet)
    if name_tokens and title_hits > 0:
        score += 0.3 * (title_hits / len(name_tokens))
        reasons.append(f"title_snippet_tokens:{title_hits}/{len(name_tokens)}")

    if company.city and company.city.lower() in title_snippet:
        score += 0.15
        reasons.append("city_match")

    if company.primary_phone_raw:
        phone_digits = re.sub(r"\D+", "", company.primary_phone_raw)[-7:]
        snippet_digits = re.sub(r"\D+", "", hit.snippet)
        if len(phone_digits) == 7 and phone_digits in snippet_digits:
            score += 0.25
            reasons.append("phone_digits_in_snippet")

    if hit.position <= 3:
        score += 0.05

    return round(min(score, 1.0), 3), reasons


class SearchEngine:
    def __init__(self, db: Session, safety: APISafetyManager, http_client: httpx.Client | None = None):
        self.db = db
        self.safety = safety
        self.http_client = http_client

    def run_company_search(
        self,
        company: Company,
        job_id: uuid.UUID | None = None,
        search_website: bool = True,
        search_socials: bool = True,
        force_refresh: bool = False,
    ) -> dict:
        provider = resolve_search_provider(self.db, self.safety, http_client=self.http_client)
        if provider is None:
            return {
                "configured": False,
                "provider": None,
                "discovered_website": None,
                "website_confidence": None,
                "hits": [],
                "warning": "No active search provider configured",
            }

        cat = self.db.scalar(
            select(Category.name)
            .join(CompanyCategory, CompanyCategory.category_id == Category.id)
            .where(CompanyCategory.company_id == company.id)
            .limit(1)
        )

        all_hits: list[SearchHit] = []
        discovered_website: str | None = None
        website_confidence: str | None = None
        website_reasons: list[str] = []

        if search_website and not company.website_url:
            query = build_official_website_query(company, cat)
            hits = self._execute_or_cache(provider, company.id, job_id, query, "official_website", force_refresh)
            all_hits.extend(hits)
            best_score = 0.0
            best_hit: SearchHit | None = None
            best_reasons: list[str] = []
            for hit in hits:
                sc, reasons = score_official_website_candidate(hit, company)
                if sc > best_score:
                    best_score = sc
                    best_hit = hit
                    best_reasons = reasons

            if best_hit and best_score >= 0.45:
                norm_url = normalize_url_and_domain(best_hit.url)
                if norm_url.clean_url:
                    discovered_website = norm_url.clean_url
                    website_confidence = "High" if best_score >= 0.7 else "Medium"
                    website_reasons = best_reasons
                    # Update stored SearchResult with selected URL
                    sr = self.db.scalar(
                        select(SearchResult)
                        .where(SearchResult.company_id == company.id, SearchResult.query == query)
                        .order_by(desc(SearchResult.created_at))
                    )
                    if sr:
                        sr.selected_url = discovered_website
                        self.db.commit()

        if search_socials:
            soc_query = build_social_discovery_query(company)
            soc_hits = self._execute_or_cache(provider, company.id, job_id, soc_query, "social_profile", force_refresh)
            all_hits.extend(soc_hits)

        return {
            "configured": True,
            "provider": provider.provider_key,
            "discovered_website": discovered_website,
            "website_confidence": website_confidence,
            "website_reasons": website_reasons,
            "hits": all_hits,
            "warning": None,
        }

    def _execute_or_cache(
        self,
        provider: SearchProvider,
        company_id: uuid.UUID,
        job_id: uuid.UUID | None,
        query: str,
        purpose: str,
        force_refresh: bool,
    ) -> list[SearchHit]:
        if not force_refresh:
            cutoff = datetime.now(timezone.utc) - timedelta(days=7)
            cached = self.db.scalar(
                select(SearchResult)
                .where(
                    SearchResult.company_id == company_id,
                    SearchResult.provider == provider.provider_key,
                    SearchResult.query == query,
                    SearchResult.created_at >= cutoff,
                )
                .order_by(desc(SearchResult.created_at))
            )
            if cached and isinstance(cached.results_payload, list):
                self.safety.log_usage(
                    provider_key=provider.provider_key,
                    operation=f"cache_hit:{purpose}",
                    status_code=200,
                    success=True,
                    latency_ms=0,
                    cached=True,
                )
                return [
                    SearchHit(
                        title=str(h.get("title") or ""),
                        url=str(h.get("url") or ""),
                        snippet=str(h.get("snippet") or ""),
                        provider=provider.provider_key,
                        position=int(h.get("position") or idx + 1),
                    )
                    for idx, h in enumerate(cached.results_payload)
                ]

        hits = provider.search(query=query, count=8)
        payload = [
            {"title": h.title, "url": h.url, "snippet": h.snippet, "position": h.position}
            for h in hits
        ]
        self.db.add(
            SearchResult(
                company_id=company_id,
                job_id=job_id,
                provider=provider.provider_key,
                query=query,
                query_purpose=purpose,
                results_payload=payload,
            )
        )
        self.db.commit()
        return hits
