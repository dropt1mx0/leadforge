import re
from dataclasses import dataclass

from app.db.models import Company
from app.services.normalizer import extract_handle_from_url, normalize_url_and_domain
from app.services.scanner.website_scanner import ExtractedLinkCandidate
from app.services.search.base import SearchHit

NON_OFFICIAL_PATH_PREFIXES = {
    "instagram": {"p", "reel", "reels", "explore", "stories", "accounts"},
    "facebook": {"sharer.php", "share.php", "groups", "events", "marketplace", "watch"},
    "linkedin": {"posts", "pulse", "jobs", "learning"},
    "tiktok": {"tag", "music", "discover"},
    "youtube": {"watch", "shorts", "playlist"},
    "x": {"intent", "share", "hashtag", "search"},
    "pinterest": {"pin", "search"},
}


@dataclass
class DiscoveredSocialCandidate:
    platform: str
    url: str
    handle: str | None
    is_official: bool
    confidence: str
    status: str
    source_type: str
    source_url: str
    evidence_snippet: str


@dataclass
class DiscoveredMessengerCandidate:
    platform: str
    public_link: str
    identifier: str | None
    status: str  # Public Link Found, Link Available, Not Found, Unable to Verify, Manual Verification Required
    confidence: str
    source_type: str
    source_url: str
    evidence_snippet: str


def _is_non_official_content_link(platform: str, url: str) -> bool:
    from urllib.parse import urlparse

    segs = [s.lower() for s in urlparse(url).path.strip("/").split("/") if s]
    if not segs:
        return True
    blocked = NON_OFFICIAL_PATH_PREFIXES.get(platform, set())
    return segs[0] in blocked


def _score_social_match(company: Company, url: str, handle: str | None, text_context: str) -> tuple[bool, str]:
    tokens = [t for t in re.findall(r"\w+", company.normalized_name.lower()) if len(t) >= 3]
    joined = f"{handle or ''} {url} {text_context}".lower()
    token_hits = sum(1 for tok in tokens if tok in joined)

    city_hit = bool(company.city and company.city.lower() in text_context.lower())
    handle_clean = re.sub(r"[^a-z0-9]", "", (handle or "").lower())
    name_clean = re.sub(r"[^a-z0-9]", "", company.normalized_name.lower())

    if name_clean and handle_clean and (name_clean in handle_clean or handle_clean in name_clean):
        return True, "High" if city_hit else "Medium"
    if tokens and token_hits >= max(1, len(tokens) // 2) and city_hit:
        return True, "Medium"
    if tokens and token_hits > 0:
        return False, "Low"
    return False, "Low"


def collect_social_and_messenger_candidates(
    company: Company,
    website_social_links: list[ExtractedLinkCandidate],
    website_messenger_links: list[ExtractedLinkCandidate],
    search_hits: list[SearchHit],
    website_verified: bool,
) -> tuple[list[DiscoveredSocialCandidate], list[DiscoveredMessengerCandidate]]:
    socials: list[DiscoveredSocialCandidate] = []
    messengers: list[DiscoveredMessengerCandidate] = []
    seen_social: set[tuple[str, str]] = set()
    seen_msg: set[tuple[str, str]] = set()

    # 1. Candidates linked directly from the company's own website (strongest signal!)
    for link in website_social_links:
        if _is_non_official_content_link(link.platform, link.url):
            continue
        key = (link.platform, link.url)
        if key in seen_social:
            continue
        seen_social.add(key)
        socials.append(
            DiscoveredSocialCandidate(
                platform=link.platform,
                url=link.url,
                handle=link.handle_or_id,
                is_official=True,
                confidence="High" if website_verified else "Medium",
                status="Verified" if website_verified else "Discovered",
                source_type="website_scan",
                source_url=link.source_url,
                evidence_snippet=f"Linked directly from official website ({link.source_url})",
            )
        )

    for link in website_messenger_links:
        key = (link.platform, link.url)
        if key in seen_msg:
            continue
        seen_msg.add(key)
        messengers.append(
            DiscoveredMessengerCandidate(
                platform=link.platform,
                public_link=link.url,
                identifier=link.handle_or_id,
                status="Public Link Found",
                confidence="High" if website_verified else "Medium",
                source_type="website_scan",
                source_url=link.source_url,
                evidence_snippet=f"Published public {link.platform} link on {link.source_url}",
            )
        )

    # 2. Candidates discovered via external search API (scored strictly; never bulk phone-probing!)
    for hit in search_hits:
        norm = normalize_url_and_domain(hit.url)
        if not norm.clean_url:
            continue
        if norm.is_messenger and norm.messenger_platform:
            key = (norm.messenger_platform, norm.clean_url)
            if key in seen_msg:
                continue
            ident = extract_handle_from_url(norm.clean_url, norm.messenger_platform)
            is_official, conf = _score_social_match(company, norm.clean_url, ident, f"{hit.title} {hit.snippet}")
            if not is_official and conf == "Low":
                status = "Manual Verification Required"
            else:
                status = "Public Link Found"
            seen_msg.add(key)
            messengers.append(
                DiscoveredMessengerCandidate(
                    platform=norm.messenger_platform,
                    public_link=norm.clean_url,
                    identifier=ident,
                    status=status,
                    confidence=conf,
                    source_type="search_api",
                    source_url=hit.url,
                    evidence_snippet=f"{hit.title}: {hit.snippet[:160]}",
                )
            )
        elif norm.is_social and norm.social_platform:
            if _is_non_official_content_link(norm.social_platform, norm.clean_url):
                continue
            key = (norm.social_platform, norm.clean_url)
            if key in seen_social:
                continue
            handle = extract_handle_from_url(norm.clean_url, norm.social_platform)
            is_official, conf = _score_social_match(company, norm.clean_url, handle, f"{hit.title} {hit.snippet}")
            seen_social.add(key)
            socials.append(
                DiscoveredSocialCandidate(
                    platform=norm.social_platform,
                    url=norm.clean_url,
                    handle=handle,
                    is_official=is_official,
                    confidence=conf,
                    status="Discovered" if is_official else "Unverified",
                    source_type="search_api",
                    source_url=hit.url,
                    evidence_snippet=f"{hit.title}: {hit.snippet[:160]}",
                )
            )

    return socials, messengers
