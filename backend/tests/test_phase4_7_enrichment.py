from decimal import Decimal
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import encrypt_secret
from app.db.models import ApiIntegration, Company, Contact, MessagingAccount, SocialProfile, WebsiteScan
from app.services.api_safety import (
    APISafetyManager,
    BudgetExceededError,
    IntegrationAuthPausedError,
    IntegrationNotConfiguredError,
    RateLimitExceededError,
)
from app.services.discovery.social_messenger import collect_social_and_messenger_candidates
from app.services.scanner.website_scanner import scan_company_website
from app.services.search.base import SearchHit
from app.services.search.engine import SearchEngine, score_official_website_candidate
from app.services.security.ssrf import SSRFBlockedError, safe_fetch_url, validate_public_url
from app.services.validator import validate_and_upsert_contacts


def test_ssrf_blocks_internal_and_redirects():
    blocked_urls = [
        "http://127.0.0.1/",
        "http://localhost:8000/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.10/",
        "http://172.16.0.5/",
        "http://[::1]/",
        "http://metadata.google.internal/",
        "file:///etc/passwd",
        "https://user:pass@example.com/",
        "https://example.com:6379/",
    ]
    for bad in blocked_urls:
        with pytest.raises(SSRFBlockedError):
            validate_public_url(bad, resolve_dns=False)

    # Test redirect hop to localhost is blocked
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(SSRFBlockedError):
        safe_fetch_url("https://public-example.com/", client=client, resolve_dns=False)


def test_api_safety_manager_429_401_and_budget(db_session: Session):
    safety = APISafetyManager(db_session, redis_client=None)
    # Initially brave_search has no key
    with pytest.raises(IntegrationNotConfiguredError):
        safety.get_api_key("brave_search")

    integ = db_session.scalar(select(ApiIntegration).where(ApiIntegration.provider_key == "brave_search"))
    assert integ is not None
    integ.encrypted_api_key = encrypt_secret("test_brave_token")
    integ.is_enabled = True
    integ.status = "active"
    integ.rate_limit_rpm = 100
    integ.daily_request_limit = 5
    integ.monthly_budget_usd = Decimal("0.02")
    db_session.commit()

    # Simulate 429 Retry-After=0.5 then 200 OK
    attempts = {"n": 0}

    def retry_handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.1"})
        return httpx.Response(200, json={"web": {"results": []}})

    client = httpx.Client(transport=httpx.MockTransport(retry_handler))
    res = safety.request_json(
        provider_key="brave_search",
        operation="web_search",
        method="GET",
        url="https://api.search.brave.com/res/v1/web/search",
        estimated_cost_usd=Decimal("0.01"),
        http_client=client,
    )
    assert res == {"web": {"results": []}}
    assert attempts["n"] == 2

    # Simulate 401 -> circuit breaker pauses integration
    def auth_fail_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid token"})

    client_401 = httpx.Client(transport=httpx.MockTransport(auth_fail_handler))
    with pytest.raises(IntegrationAuthPausedError):
        safety.request_json(
            provider_key="brave_search",
            operation="web_search",
            method="GET",
            url="https://api.search.brave.com/res/v1/web/search",
            http_client=client_401,
        )
    db_session.refresh(integ)
    assert integ.status == "paused_auth_error"

    # Reset and test budget cap
    integ.status = "active"
    integ.monthly_budget_usd = Decimal("0.005")
    db_session.commit()
    with pytest.raises(BudgetExceededError):
        safety.check_limits_and_budget(integ)


def test_search_scanner_discovery_and_validator_idempotency(db_session: Session):
    company = Company(
        canonical_name="Buffalo Roofing",
        normalized_name="buffalo roofing",
        primary_phone_e164="+17164447663",
        primary_phone_raw="+1 716-444-7663",
        city="Williamsville",
        country_code="US",
        website_status="missing",
    )
    db_session.add(company)
    db_session.commit()

    # Enable Brave search with mocked transport
    integ = db_session.scalar(select(ApiIntegration).where(ApiIntegration.provider_key == "brave_search"))
    integ.encrypted_api_key = encrypt_secret("brave_demo_key")
    integ.is_enabled = True
    integ.status = "active"
    db_session.commit()

    def brave_handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params.get("q", "")
        if "site:instagram.com" in q:
            return httpx.Response(
                200,
                json={
                    "web": {
                        "results": [
                            {
                                "title": "Buffalo Roofing (@buffaloroofing) • Instagram",
                                "url": "https://www.instagram.com/buffaloroofing/",
                                "description": "Roofing in Williamsville NY",
                            },
                            {
                                "title": "Random Reel",
                                "url": "https://www.instagram.com/reel/ABC123/",
                                "description": "Ignore reel posts",
                            },
                        ]
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {
                            "title": "Buffalo Roofing - Yelp",
                            "url": "https://www.yelp.com/biz/buffalo-roofing",
                            "description": "Reviews in Williamsville",
                        },
                        {
                            "title": "Buffalo Roofing | Williamsville NY Roofers",
                            "url": "https://www.buffaloroofing.com/?utm_source=brave",
                            "description": "Call +1 716-444-7663 for roof repair in Williamsville",
                        },
                    ]
                }
            },
        )

    safety = APISafetyManager(db_session, redis_client=None)
    search_engine = SearchEngine(db_session, safety, http_client=httpx.Client(transport=httpx.MockTransport(brave_handler)))
    search_out = search_engine.run_company_search(company)
    assert search_out["configured"] is True
    assert search_out["discovered_website"] == "https://www.buffaloroofing.com/"

    # Verify yelp was scored 0
    yelp_score, _ = score_official_website_candidate(
        SearchHit("Buffalo Roofing", "https://www.yelp.com/biz/buffalo-roofing", "", "brave_search", 1),
        company,
    )
    assert yelp_score == 0.0

    # Mock target website HTML pages
    def site_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/contact":
            return httpx.Response(
                200,
                text="""
                <html><head><title>Contact Buffalo Roofing</title><meta name="viewport" content="width=device-width"></head>
                <body>
                    <form id="contact-form" method="post">
                        <input type="email" name="email" />
                        <textarea name="message"></textarea>
                    </form>
                    <a href="mailto:sales@buffaloroofing.com">Sales</a>
                    <a href="https://t.me/buffaloroofing_official">Telegram</a>
                    <a href="https://wa.me/17164447663">WhatsApp</a>
                    <a href="https://invite.viber.com/?g2=TESTGROUP">Viber</a>
                </body></html>
                """,
            )
        if path == "/services":
            return httpx.Response(
                200,
                text="<html><head><meta name='viewport' content='width=device-width'></head><body>Roofing services</body></html>",
            )
        return httpx.Response(
            200,
            text="""
            <html>
              <head>
                <title>Buffalo Roofing</title>
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <meta name="description" content="Trusted roofers in Williamsville">
              </head>
              <body>
                <nav>
                  <a href="/contact">Contact Us</a>
                  <a href="/services">Our Services</a>
                  <a href="/about">About</a>
                </nav>
                <footer>
                  <a href="mailto:info@buffaloroofing.com">info@buffaloroofing.com</a>
                  <a href="tel:+17164447663">+1 716-444-7663</a>
                  <a href="https://linkedin.com/company/buffalo-roofing">LinkedIn</a>
                </footer>
              </body>
            </html>
            """,
        )

    site_client = httpx.Client(transport=httpx.MockTransport(site_handler))
    company.website_url = search_out["discovered_website"]
    company.primary_domain = "buffaloroofing.com"
    db_session.commit()

    scan_res = scan_company_website(db_session, company, company.website_url, http_client=site_client, resolve_dns=False)
    assert scan_res.is_reachable
    assert scan_res.uses_https
    assert scan_res.has_contact_page
    assert scan_res.has_services_page
    assert scan_res.has_contact_form
    assert not scan_res.appears_outdated

    socials, messengers = collect_social_and_messenger_candidates(
        company=company,
        website_social_links=scan_res.social_links,
        website_messenger_links=scan_res.messenger_links,
        search_hits=search_out["hits"],
        website_verified=True,
    )
    validate_and_upsert_contacts(
        db_session,
        company,
        scan_res.emails,
        scan_res.phones,
        socials,
        messengers,
        website_verified=True,
    )
    # Re-run validation to verify ZERO duplicates on re-scan!
    validate_and_upsert_contacts(
        db_session,
        company,
        scan_res.emails,
        scan_res.phones,
        socials,
        messengers,
        website_verified=True,
    )

    emails = list(db_session.scalars(select(Contact).where(Contact.company_id == company.id, Contact.contact_type == "email")))
    assert {e.value_normalized for e in emails} == {"info@buffaloroofing.com", "sales@buffaloroofing.com"}
    assert all(e.status == "Verified" and e.confidence == "High" for e in emails)

    soc_rows = list(db_session.scalars(select(SocialProfile).where(SocialProfile.company_id == company.id)))
    assert {s.platform for s in soc_rows} == {"linkedin", "instagram"}

    msg_rows = list(db_session.scalars(select(MessagingAccount).where(MessagingAccount.company_id == company.id)))
    assert {m.platform for m in msg_rows} == {"telegram", "whatsapp", "viber"}
    assert all(m.status == "Public Link Found" for m in msg_rows)
    assert db_session.scalar(select(WebsiteScan).where(WebsiteScan.company_id == company.id)) is not None
