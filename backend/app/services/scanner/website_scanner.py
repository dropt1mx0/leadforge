from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AppSetting, Company, WebsiteScan
from app.services.normalizer import (
    extract_handle_from_url,
    normalize_emails,
    normalize_phone,
    normalize_url_and_domain,
)
from app.services.security.ssrf import SSRFBlockedError, safe_fetch_url

EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,12}")
PHONE_TEXT_REGEX = re.compile(r"(?:\+?\d[\d\s\-().]{6,18}\d)")
COPYRIGHT_YEAR_REGEX = re.compile(r"(?:©|copyright)\s*(?:19\d{2}|20\d{2})(?:\s*[-–]\s*(20\d{2}))?", re.IGNORECASE)

CONTACT_PATH_HINTS = ("contact", "kontakt", "get-in-touch", "reach-us", "связаться", "контакты")
ABOUT_PATH_HINTS = ("about", "who-we-are", "company", "our-story", "о-нас", "о-компании")
SERVICES_PATH_HINTS = ("service", "services", "solutions", "what-we-do", "offerings", "услуги", "сервисы")


@dataclass
class ExtractedContactCandidate:
    value_raw: str
    value_normalized: str
    contact_type: str  # email, phone
    role: str
    country_code: str | None
    source_url: str
    evidence_snippet: str


@dataclass
class ExtractedLinkCandidate:
    platform: str
    url: str
    handle_or_id: str | None
    source_url: str
    category: str  # social, messenger


@dataclass
class WebsiteScanResult:
    url_scanned: str
    final_url: str | None = None
    http_status: int | None = None
    is_reachable: bool = False
    uses_https: bool = False
    redirect_chain: list[dict[str, object]] = field(default_factory=list)
    cross_domain_redirect: bool = False
    robots_allowed: bool | None = None
    has_contact_page: bool = False
    has_about_page: bool = False
    has_services_page: bool = False
    has_contact_form: bool = False
    appears_outdated: bool = False
    page_title: str | None = None
    meta_description: str | None = None
    tech_hints: dict[str, object] = field(default_factory=dict)
    pages_crawled: list[str] = field(default_factory=list)
    emails: list[ExtractedContactCandidate] = field(default_factory=list)
    phones: list[ExtractedContactCandidate] = field(default_factory=list)
    social_links: list[ExtractedLinkCandidate] = field(default_factory=list)
    messenger_links: list[ExtractedLinkCandidate] = field(default_factory=list)
    error_message: str | None = None


def _check_robots_txt(
    base_url: str,
    user_agent: str,
    http_client: httpx.Client | None,
    timeout_seconds: float,
    resolve_dns: bool,
) -> bool:
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = safe_fetch_url(
            robots_url,
            client=http_client,
            timeout_seconds=min(timeout_seconds, 6.0),
            max_bytes=262_144,
            user_agent=user_agent,
            resolve_dns=resolve_dns,
        )
        if resp.status_code >= 400:
            return True
        rp = RobotFileParser()
        rp.parse(resp.text.splitlines())
        return rp.can_fetch(user_agent, base_url)
    except SSRFBlockedError:
        raise
    except Exception:
        return True


def _detect_contact_form(soup: BeautifulSoup) -> bool:
    for form in soup.find_all("form"):
        role = (form.get("role") or "").lower()
        action = (form.get("action") or "").lower()
        form_id = (form.get("id") or "").lower()
        form_class = " ".join(form.get("class") or []).lower()
        if role == "search" or "search" in form_id or "search" in action:
            continue
        has_textarea = form.find("textarea") is not None
        email_input = form.find("input", attrs={"type": re.compile(r"^(email|tel)$", re.I)})
        text_inputs = form.find_all("input", attrs={"type": re.compile(r"^(text|email|tel)?$", re.I)})
        if has_textarea or (email_input and len(text_inputs) >= 1) or any(
            kw in f"{action} {form_id} {form_class}" for kw in ("contact", "quote", "estimate", "inquiry", "lead", "feedback")
        ):
            return True
    return False


def _detect_tech_and_outdated(soup: BeautifulSoup, html_text: str, uses_https: bool) -> tuple[dict[str, object], bool]:
    hints: dict[str, object] = {}
    lower_html = html_text.lower()
    gen_meta = soup.find("meta", attrs={"name": re.compile(r"^generator$", re.I)})
    if gen_meta and gen_meta.get("content"):
        hints["generator"] = str(gen_meta["content"])[:120]

    cms_sigs = {
        "WordPress": ("wp-content/", "wp-includes/"),
        "Wix": ("wixstatic.com", "wix.com"),
        "Squarespace": ("squarespace.com", "static1.squarespace.com"),
        "Shopify": ("cdn.shopify.com", "shopify"),
        "Webflow": ("webflow.com", "data-wf-site"),
        "Next.js": ("__next_data__", "_next/static"),
        "Tilda": ("tildacdn.com", "tilda"),
    }
    detected_cms = [name for name, markers in cms_sigs.items() if any(m in lower_html for m in markers)]
    if detected_cms:
        hints["stack"] = detected_cms

    has_viewport = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)}) is not None
    hints["has_viewport_meta"] = has_viewport

    deprecated_tags = bool(soup.find(["font", "marquee", "frameset", "center"]))
    copyright_years = []
    for m in COPYRIGHT_YEAR_REGEX.finditer(soup.get_text(" ", strip=True)[:8000]):
        yr = m.group(2) or m.group(0)[-4:]
        if yr.isdigit():
            copyright_years.append(int(yr))
    latest_copyright = max(copyright_years) if copyright_years else None
    if latest_copyright:
        hints["latest_copyright_year"] = latest_copyright

    appears_outdated = (
        not has_viewport
        or deprecated_tags
        or not uses_https
        or (latest_copyright is not None and latest_copyright <= 2019)
    )
    return hints, appears_outdated


def _extract_from_soup(
    soup: BeautifulSoup,
    page_url: str,
    country_hint: str | None,
    seen_emails: set[str],
    seen_phones: set[str],
    seen_links: set[tuple[str, str]],
    result: WebsiteScanResult,
) -> list[tuple[str, str]]:
    discovered_internal: list[tuple[str, str]] = []
    base_host = (urlparse(page_url).hostname or "").lower().removeprefix("www.")

    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if not href or href.startswith(("#", "javascript:", "data:")):
            continue
        lower_href = href.lower()

        if lower_href.startswith("mailto:"):
            addr_part = href[7:].split("?")[0].strip()
            for email_addr, role in normalize_emails(addr_part):
                if email_addr not in seen_emails:
                    seen_emails.add(email_addr)
                    result.emails.append(
                        ExtractedContactCandidate(
                            value_raw=addr_part,
                            value_normalized=email_addr,
                            contact_type="email",
                            role=role,
                            country_code=None,
                            source_url=page_url,
                            evidence_snippet=f"mailto link: {a.get_text(' ', strip=True)[:80] or email_addr}",
                        )
                    )
            continue

        if lower_href.startswith("tel:"):
            tel_part = href[4:].split("?")[0].strip()
            for p in normalize_phone(tel_part, default_region=country_hint):
                key = p.e164 or re.sub(r"\D+", "", p.raw)
                if key and key not in seen_phones:
                    seen_phones.add(key)
                    result.phones.append(
                        ExtractedContactCandidate(
                            value_raw=p.raw,
                            value_normalized=key,
                            contact_type="phone",
                            role="primary" if not result.phones else "additional",
                            country_code=p.country_code,
                            source_url=page_url,
                            evidence_snippet=f"tel link: {tel_part}",
                        )
                    )
            continue

        if lower_href.startswith("viber://"):
            key = ("viber", href)
            if key not in seen_links:
                seen_links.add(key)
                result.messenger_links.append(
                    ExtractedLinkCandidate(
                        platform="viber",
                        url=href,
                        handle_or_id=None,
                        source_url=page_url,
                        category="messenger",
                    )
                )
            continue

        abs_url = urljoin(page_url, href)
        norm = normalize_url_and_domain(abs_url)
        if not norm.clean_url:
            continue

        if norm.is_messenger and norm.messenger_platform:
            key = (norm.messenger_platform, norm.clean_url)
            if key not in seen_links:
                seen_links.add(key)
                result.messenger_links.append(
                    ExtractedLinkCandidate(
                        platform=norm.messenger_platform,
                        url=norm.clean_url,
                        handle_or_id=extract_handle_from_url(norm.clean_url, norm.messenger_platform),
                        source_url=page_url,
                        category="messenger",
                    )
                )
            continue

        if norm.is_social and norm.social_platform:
            key = (norm.social_platform, norm.clean_url)
            if key not in seen_links:
                seen_links.add(key)
                result.social_links.append(
                    ExtractedLinkCandidate(
                        platform=norm.social_platform,
                        url=norm.clean_url,
                        handle_or_id=extract_handle_from_url(norm.clean_url, norm.social_platform),
                        source_url=page_url,
                        category="social",
                    )
                )
            continue

        link_host = (urlparse(norm.clean_url).hostname or "").lower().removeprefix("www.")
        if link_host == base_host:
            label = f"{urlparse(norm.clean_url).path.lower()} {a.get_text(' ', strip=True).lower()}"
            if any(h in label for h in CONTACT_PATH_HINTS):
                result.has_contact_page = True
                discovered_internal.append(("contact", norm.clean_url))
            elif any(h in label for h in ABOUT_PATH_HINTS):
                result.has_about_page = True
                discovered_internal.append(("about", norm.clean_url))
            elif any(h in label for h in SERVICES_PATH_HINTS):
                result.has_services_page = True
                discovered_internal.append(("services", norm.clean_url))

    # Extract visible emails & phones from page text (including footer)
    text_blob = soup.get_text(" ", strip=True)
    for raw_email in EMAIL_REGEX.findall(text_blob):
        for email_addr, role in normalize_emails(raw_email):
            if email_addr not in seen_emails:
                seen_emails.add(email_addr)
                result.emails.append(
                    ExtractedContactCandidate(
                        value_raw=raw_email,
                        value_normalized=email_addr,
                        contact_type="email",
                        role=role,
                        country_code=None,
                        source_url=page_url,
                        evidence_snippet=f"Found in visible text on {page_url}",
                    )
                )

    for match in PHONE_TEXT_REGEX.findall(text_blob):
        digits_only = re.sub(r"\D+", "", match)
        if len(digits_only) < 10 or len(digits_only) > 15:
            continue
        for p in normalize_phone(match, default_region=country_hint):
            if not p.is_valid_format or not p.e164:
                continue
            if p.e164 not in seen_phones:
                seen_phones.add(p.e164)
                result.phones.append(
                    ExtractedContactCandidate(
                        value_raw=p.raw,
                        value_normalized=p.e164,
                        contact_type="phone",
                        role="primary" if not result.phones else "additional",
                        country_code=p.country_code,
                        source_url=page_url,
                        evidence_snippet=f"Phone text on {page_url}",
                    )
                )

    return discovered_internal


def scan_company_website(
    db: Session,
    company: Company,
    target_url: str,
    http_client: httpx.Client | None = None,
    resolve_dns: bool = True,
) -> WebsiteScanResult:
    settings = get_settings()
    scanner_cfg_row = db.get(AppSetting, "scanner_config")
    cfg = scanner_cfg_row.value if scanner_cfg_row else {}
    timeout = float(cfg.get("timeout_seconds", settings.scanner_timeout_seconds))
    max_pages = int(cfg.get("max_pages_per_site", settings.scanner_max_pages_per_site))
    respect_robots = bool(cfg.get("respect_robots_txt", settings.scanner_respect_robots_txt))
    user_agent = settings.scanner_user_agent

    result = WebsiteScanResult(url_scanned=target_url)

    try:
        if respect_robots:
            allowed = _check_robots_txt(target_url, user_agent, http_client, timeout, resolve_dns)
            result.robots_allowed = allowed
            if not allowed:
                result.error_message = "Blocked by target site's robots.txt"
                _save_website_scan(db, company, result)
                return result
        else:
            result.robots_allowed = True

        home_resp = safe_fetch_url(
            target_url,
            client=http_client,
            timeout_seconds=timeout,
            max_bytes=settings.scanner_max_response_bytes,
            user_agent=user_agent,
            resolve_dns=resolve_dns,
        )
        result.final_url = home_resp.final_url
        result.http_status = home_resp.status_code
        result.redirect_chain = home_resp.redirect_chain
        result.cross_domain_redirect = home_resp.cross_domain_redirect
        result.uses_https = home_resp.final_url.lower().startswith("https://")
        result.is_reachable = 200 <= home_resp.status_code < 400

        if not result.is_reachable:
            result.error_message = f"HTTP {home_resp.status_code}"
            _save_website_scan(db, company, result)
            return result

        soup = BeautifulSoup(home_resp.text, "lxml")
        if soup.title and soup.title.string:
            result.page_title = soup.title.string.strip()[:300]
        desc_meta = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
        if desc_meta and desc_meta.get("content"):
            result.meta_description = str(desc_meta["content"]).strip()[:500]

        result.has_contact_form = _detect_contact_form(soup)
        tech_hints, appears_outdated = _detect_tech_and_outdated(soup, home_resp.text, result.uses_https)
        result.tech_hints = tech_hints
        result.appears_outdated = appears_outdated
        result.pages_crawled.append(home_resp.final_url)

        seen_emails: set[str] = set()
        seen_phones: set[str] = set()
        seen_links: set[tuple[str, str]] = set()

        discovered_internal = _extract_from_soup(
            soup,
            home_resp.final_url,
            company.country_code,
            seen_emails,
            seen_phones,
            seen_links,
            result,
        )

        # Crawl key internal pages (Contact / About / Services) up to max_pages
        to_crawl: list[str] = []
        for _kind, internal_url in discovered_internal:
            if internal_url not in result.pages_crawled and internal_url not in to_crawl:
                to_crawl.append(internal_url)
        for fallback_slug in ("/contact", "/about", "/services"):
            cand_url = urljoin(home_resp.final_url, fallback_slug)
            if cand_url not in result.pages_crawled and cand_url not in to_crawl:
                to_crawl.append(cand_url)

        for sub_url in to_crawl:
            if len(result.pages_crawled) >= max_pages:
                break
            try:
                sub_resp = safe_fetch_url(
                    sub_url,
                    client=http_client,
                    timeout_seconds=timeout,
                    max_bytes=settings.scanner_max_response_bytes,
                    user_agent=user_agent,
                    resolve_dns=resolve_dns,
                )
                if 200 <= sub_resp.status_code < 400:
                    result.pages_crawled.append(sub_resp.final_url)
                    sub_path = urlparse(sub_resp.final_url).path.lower()
                    if any(h in sub_path for h in CONTACT_PATH_HINTS):
                        result.has_contact_page = True
                    if any(h in sub_path for h in ABOUT_PATH_HINTS):
                        result.has_about_page = True
                    if any(h in sub_path for h in SERVICES_PATH_HINTS):
                        result.has_services_page = True
                    sub_soup = BeautifulSoup(sub_resp.text, "lxml")
                    if not result.has_contact_form and _detect_contact_form(sub_soup):
                        result.has_contact_form = True
                    _extract_from_soup(
                        sub_soup,
                        sub_resp.final_url,
                        company.country_code,
                        seen_emails,
                        seen_phones,
                        seen_links,
                        result,
                    )
            except Exception:
                continue

    except SSRFBlockedError as exc:
        result.error_message = f"Security block (SSRF): {exc}"
    except httpx.HTTPError as exc:
        result.error_message = f"HTTP error: {exc}"
    except Exception as exc:
        result.error_message = f"Scan error: {exc}"

    _save_website_scan(db, company, result)
    return result


def _save_website_scan(db: Session, company: Company, result: WebsiteScanResult) -> WebsiteScan:
    scan = WebsiteScan(
        company_id=company.id,
        url_scanned=result.url_scanned,
        final_url=result.final_url,
        http_status=result.http_status,
        is_reachable=result.is_reachable,
        uses_https=result.uses_https,
        redirect_chain=result.redirect_chain,
        cross_domain_redirect=result.cross_domain_redirect,
        robots_allowed=result.robots_allowed,
        has_contact_page=result.has_contact_page,
        has_about_page=result.has_about_page,
        has_services_page=result.has_services_page,
        has_contact_form=result.has_contact_form,
        appears_outdated=result.appears_outdated,
        page_title=result.page_title,
        meta_description=result.meta_description,
        tech_hints=result.tech_hints,
        pages_crawled=result.pages_crawled,
        extracted_summary={
            "emails_found": len(result.emails),
            "phones_found": len(result.phones),
            "social_links_found": len(result.social_links),
            "messenger_links_found": len(result.messenger_links),
        },
        error_message=result.error_message,
        scanned_at=datetime.now(timezone.utc),
    )
    db.add(scan)
    company.has_https = result.uses_https if result.is_reachable else company.has_https
    if result.is_reachable:
        company.website_status = "redirected" if result.cross_domain_redirect else "reachable"
    elif result.url_scanned:
        company.website_status = "unreachable"
    db.commit()
    return scan
