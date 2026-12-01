from datetime import datetime, timezone
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Company, VerificationLog
from app.services.api_safety import APISafetyError, APISafetyManager
from app.services.discovery.social_messenger import collect_social_and_messenger_candidates
from app.services.intelligence import analyze_company_intelligence
from app.services.normalizer import normalize_url_and_domain
from app.services.scanner.website_scanner import WebsiteScanResult, scan_company_website
from app.services.search.engine import SearchEngine
from app.services.validator import validate_and_upsert_contacts

logger = get_logger(__name__)


def enrich_company(
    db: Session,
    company_id: uuid.UUID,
    job_id: uuid.UUID | None = None,
    scan_mode: str = "deep_scan",
    force_refresh: bool = False,
    search_http_client: httpx.Client | None = None,
    site_http_client: httpx.Client | None = None,
    ai_http_client: httpx.Client | None = None,
    resolve_dns: bool = True,
) -> dict:
    company = db.get(Company, company_id)
    if not company or company.merged_into_id is not None:
        raise ValueError(f"Company {company_id} not found or merged")

    company.processing_status = "scanning"
    db.commit()

    warnings: list[str] = []
    safety = APISafetyManager(db)
    search_hits = []
    website_confidence: str | None = None

    run_search = scan_mode in {"deep_scan", "manual_scan", "bulk_scan"}
    run_ai = scan_mode in {"deep_scan", "manual_scan", "bulk_scan"}

    # 1. External Search (if enabled for mode and search provider configured)
    if run_search:
        try:
            search_engine = SearchEngine(db, safety, http_client=search_http_client)
            search_res = search_engine.run_company_search(
                company=company,
                job_id=job_id,
                search_website=(not company.website_url),
                search_socials=True,
                force_refresh=force_refresh,
            )
            if not search_res.get("configured"):
                warnings.append(str(search_res.get("warning") or "Search provider not configured"))
            else:
                search_hits = search_res.get("hits") or []
                discovered_url = search_res.get("discovered_website")
                website_confidence = search_res.get("website_confidence")
                if discovered_url and not company.website_url:
                    norm_url = normalize_url_and_domain(discovered_url)
                    company.website_url = norm_url.clean_url or discovered_url
                    company.primary_domain = norm_url.domain
                    company.website_status = "discovered"
                    company.has_https = company.website_url.startswith("https://")
                    db.add(
                        VerificationLog(
                            company_id=company.id,
                            entity_type="website",
                            entity_id=company.id,
                            action="discovered_website",
                            previous_value=None,
                            new_value={"url": company.website_url, "confidence": website_confidence},
                            actor="system:search_engine",
                            notes=f"Website discovered via {search_res.get('provider')}",
                        )
                    )
                    db.commit()
        except APISafetyError as exc:
            warnings.append(f"Search paused/limited: {exc}")
        except Exception as exc:
            warnings.append(f"Search error: {exc}")

    # 2. SSRF-Safe Website Scan
    scan_res: WebsiteScanResult | None = None
    if company.website_url:
        scan_res = scan_company_website(
            db=db,
            company=company,
            target_url=company.website_url,
            http_client=site_http_client,
            resolve_dns=resolve_dns,
        )
        if scan_res.error_message:
            warnings.append(f"Website scan: {scan_res.error_message}")
    else:
        company.website_status = "missing"
        db.commit()

    website_verified = bool(scan_res and scan_res.is_reachable)

    # 3. Social & Public Messenger Discovery
    socials, messengers = collect_social_and_messenger_candidates(
        company=company,
        website_social_links=scan_res.social_links if scan_res else [],
        website_messenger_links=scan_res.messenger_links if scan_res else [],
        search_hits=search_hits,
        website_verified=website_verified,
    )

    # 4. Contact Validation & Idempotent Upsert
    upsert_counts = validate_and_upsert_contacts(
        db=db,
        company=company,
        email_candidates=scan_res.emails if scan_res else [],
        phone_candidates=scan_res.phones if scan_res else [],
        social_candidates=socials,
        messenger_candidates=messengers,
        website_verified=website_verified,
    )

    # 5. Lead Intelligence (Score + Grounded AI or Deterministic Summary)
    intel = analyze_company_intelligence(
        db=db,
        company=company,
        safety=safety,
        use_ai=run_ai,
        http_client=ai_http_client,
    )

    company.processing_status = "enriched"
    company.last_checked_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "company_id": str(company.id),
        "status": company.processing_status,
        "lead_score": company.lead_score,
        "website_reachable": website_verified,
        "contacts_added": upsert_counts,
        "warnings": warnings,
        "ai_provider": intel["analysis"]["provider"],
    }
