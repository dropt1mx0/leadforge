import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import phonenumbers
import tldextract
from email_validator import EmailNotValidError, validate_email

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "yclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "source",
}

SOCIAL_DOMAINS: dict[str, str] = {
    "instagram.com": "instagram",
    "instagr.am": "instagram",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "fb.me": "facebook",
    "linkedin.com": "linkedin",
    "tiktok.com": "tiktok",
    "pinterest.com": "pinterest",
    "pin.it": "pinterest",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "twitter.com": "x",
    "x.com": "x",
}

MESSENGER_DOMAINS: dict[str, str] = {
    "t.me": "telegram",
    "telegram.me": "telegram",
    "telegram.dog": "telegram",
    "wa.me": "whatsapp",
    "api.whatsapp.com": "whatsapp",
    "chat.whatsapp.com": "whatsapp",
    "whatsapp.com": "whatsapp",
    "invite.viber.com": "viber",
    "chats.viber.com": "viber",
    "viber.com": "viber",
}

SHARED_DIRECTORY_DOMAINS = {
    "google.com",
    "maps.google.com",
    "goo.gl",
    "yelp.com",
    "linktr.ee",
    "beacons.ai",
    "taplink.cc",
    "sites.google.com",
    "wixsite.com",
    "business.site",
    "vk.com",
    "2gis.ru",
    "2gis.com",
    "yellowpages.com",
    *SOCIAL_DOMAINS.keys(),
    *MESSENGER_DOMAINS.keys(),
}

COUNTRY_NAME_TO_ISO = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "us": "US",
    "canada": "CA",
    "ca": "CA",
    "united kingdom": "GB",
    "uk": "GB",
    "great britain": "GB",
    "gb": "GB",
    "germany": "DE",
    "deutschland": "DE",
    "de": "DE",
    "france": "FR",
    "fr": "FR",
    "poland": "PL",
    "polska": "PL",
    "pl": "PL",
    "ukraine": "UA",
    "ua": "UA",
    "russia": "RU",
    "russian federation": "RU",
    "россия": "RU",
    "ru": "RU",
    "spain": "ES",
    "italy": "IT",
    "netherlands": "NL",
    "australia": "AU",
    "india": "IN",
    "israel": "IL",
    "uae": "AE",
    "united arab emirates": "AE",
}

LEGAL_SUFFIXES_RE = re.compile(
    r"\b(llc|inc|incorporated|ltd|limited|corp|corporation|co|company|pllc|lp|llp|gmbh|ag|sa|bv|ooo|zao|oao|ip|ооо|ип|зао|оао|ао)\b\.?",
    re.IGNORECASE,
)

IGNORED_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "sentry.io",
    "wixpress.com",
    "wix.com",
    "domain.com",
    "email.com",
}

IGNORED_EMAIL_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")

ADDRESS_ABBREV = {
    "street": "st",
    "str": "st",
    "road": "rd",
    "avenue": "ave",
    "boulevard": "blvd",
    "drive": "dr",
    "lane": "ln",
    "court": "ct",
    "suite": "ste",
    "улица": "ул",
    "проспект": "пр",
}


@dataclass
class NormalizedUrlResult:
    raw: str
    clean_url: str | None
    domain: str | None
    is_social: bool = False
    social_platform: str | None = None
    is_messenger: bool = False
    messenger_platform: str | None = None
    is_shared_directory: bool = False


@dataclass
class NormalizedPhoneResult:
    raw: str
    e164: str | None
    country_code: str | None
    is_valid_format: bool = False


@dataclass
class NormalizedAddressResult:
    address_line: str | None = None
    normalized_address: str | None = None
    street: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country_code: str | None = None


@dataclass
class NormalizedCompanyPayload:
    canonical_name: str
    normalized_name: str
    primary_domain: str | None = None
    website_url: str | None = None
    website_status: str = "missing"
    has_https: bool | None = None
    primary_phone_e164: str | None = None
    primary_phone_raw: str | None = None
    primary_email: str | None = None
    address: NormalizedAddressResult = field(default_factory=NormalizedAddressResult)
    categories: list[str] = field(default_factory=list)
    emails: list[tuple[str, str]] = field(default_factory=list)  # (email, role)
    phones: list[NormalizedPhoneResult] = field(default_factory=list)
    social_urls: list[tuple[str, str, str | None]] = field(default_factory=list)  # (platform, url, handle)
    messenger_links: list[tuple[str, str, str | None]] = field(default_factory=list)  # (platform, url, identifier)


def safe_json_loads(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text.lower() in {"null", "none", "nan"}:
        return None
    if text[0] in "{[":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    return text


def clean_company_name(raw: str | None) -> str:
    if not raw:
        return "Unnamed Business"
    cleaned = re.sub(r"\s+", " ", str(raw)).strip()
    return cleaned or "Unnamed Business"


def normalize_company_name(raw: str | None) -> str:
    cleaned = clean_company_name(raw).lower()
    without_legal = LEGAL_SUFFIXES_RE.sub(" ", cleaned)
    alnum = re.sub(r"[^\w\s]", " ", without_legal, flags=re.UNICODE)
    collapsed = re.sub(r"\s+", " ", alnum).strip()
    return collapsed or cleaned


def normalize_country_code(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = str(raw).strip().lower()
    if cleaned in COUNTRY_NAME_TO_ISO:
        return COUNTRY_NAME_TO_ISO[cleaned]
    if len(cleaned) == 2 and cleaned.isalpha():
        return cleaned.upper()
    return None


def parse_address(raw_address: str | None, complete_address_raw: object = None) -> NormalizedAddressResult:
    result = NormalizedAddressResult()
    parsed_complete = safe_json_loads(complete_address_raw)
    if isinstance(parsed_complete, dict):
        result.street = (str(parsed_complete.get("street") or "").strip()) or None
        result.city = (str(parsed_complete.get("city") or "").strip()) or None
        result.state = (str(parsed_complete.get("state") or "").strip()) or None
        result.postal_code = (str(parsed_complete.get("postal_code") or "").strip()) or None
        result.country_code = normalize_country_code(str(parsed_complete.get("country") or ""))

    if raw_address and str(raw_address).strip():
        result.address_line = re.sub(r"\s+", " ", str(raw_address)).strip()
        parts = [p.strip() for p in result.address_line.split(",") if p.strip()]
        if not result.country_code and parts:
            inferred = normalize_country_code(parts[-1])
            if inferred:
                result.country_code = inferred
        if not result.city and len(parts) >= 3:
            result.city = parts[-3] if normalize_country_code(parts[-1]) else parts[-2]
        if not result.state and len(parts) >= 2:
            state_zip = parts[-2] if normalize_country_code(parts[-1]) else parts[-1]
            m = re.match(r"^([A-Za-z]{2})\s+(\d{4,10}(?:-\d{4})?)$", state_zip)
            if m:
                result.state = m.group(1)
                if not result.postal_code:
                    result.postal_code = m.group(2)
    elif result.street or result.city:
        pieces = [p for p in [result.street, result.city, result.state, result.postal_code, result.country_code] if p]
        result.address_line = ", ".join(pieces)

    if result.address_line:
        tokens = re.sub(r"[^\w\s]", " ", result.address_line.lower()).split()
        norm_tokens = [ADDRESS_ABBREV.get(tok, tok) for tok in tokens]
        result.normalized_address = " ".join(norm_tokens)

    return result


def extract_handle_from_url(url: str, platform: str) -> str | None:
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        return None
    segments = [s for s in path.split("/") if s]
    if not segments:
        return None
    if platform == "linkedin" and len(segments) >= 2 and segments[0] in {"company", "in", "school"}:
        return f"{segments[0]}/{segments[1]}"
    if platform == "youtube" and segments[0] in {"channel", "c", "user"} and len(segments) >= 2:
        return f"{segments[0]}/{segments[1]}"
    return segments[0].lstrip("@")


def normalize_url_and_domain(raw_url: str | None) -> NormalizedUrlResult:
    if not raw_url:
        return NormalizedUrlResult(raw="", clean_url=None, domain=None)
    raw = str(raw_url).strip()
    if not raw or raw.lower() in {"null", "none", "nan", "-"}:
        return NormalizedUrlResult(raw=raw, clean_url=None, domain=None)

    candidate = raw
    if not re.match(r"^https?://", candidate, re.IGNORECASE):
        if "://" in candidate:
            return NormalizedUrlResult(raw=raw, clean_url=None, domain=None)
        candidate = f"https://{candidate}"

    parsed = urlparse(candidate)
    if not parsed.netloc:
        return NormalizedUrlResult(raw=raw, clean_url=None, domain=None)

    host = parsed.netloc.split("@")[-1].split(":")[0].lower().strip(".")
    if host.startswith("www."):
        host = host[4:]

    ext = tldextract.extract(host)
    if not ext.domain or not ext.suffix:
        return NormalizedUrlResult(raw=raw, clean_url=None, domain=None)
    registrable = f"{ext.domain}.{ext.suffix}".lower()

    clean_query_items = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False) if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    clean_query = urlencode(clean_query_items)
    clean_path = parsed.path or "/"
    if clean_path != "/" and clean_path.endswith("/"):
        clean_path = clean_path.rstrip("/")

    clean_url = urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), clean_path, "", clean_query, ""))

    social_platform = SOCIAL_DOMAINS.get(registrable) or SOCIAL_DOMAINS.get(host)
    messenger_platform = MESSENGER_DOMAINS.get(host) or MESSENGER_DOMAINS.get(registrable)
    is_shared = registrable in SHARED_DIRECTORY_DOMAINS or host in SHARED_DIRECTORY_DOMAINS

    return NormalizedUrlResult(
        raw=raw,
        clean_url=clean_url,
        domain=host,
        is_social=social_platform is not None,
        social_platform=social_platform,
        is_messenger=messenger_platform is not None,
        messenger_platform=messenger_platform,
        is_shared_directory=is_shared,
    )


def normalize_phone(raw_phone: str | None, default_region: str | None = None) -> list[NormalizedPhoneResult]:
    if not raw_phone:
        return []
    text = str(raw_phone).strip()
    if not text or text.lower() in {"null", "none", "nan"}:
        return []

    parts = [p.strip() for p in re.split(r"[;\n|]+", text) if p.strip()]
    results: list[NormalizedPhoneResult] = []
    seen: set[str] = set()
    for part in parts:
        region = default_region if default_region and len(default_region) == 2 else None
        try:
            parsed = phonenumbers.parse(part, region)
            is_valid = phonenumbers.is_valid_number(parsed)
            if is_valid:
                e164 = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
                iso = phonenumbers.region_code_for_number(parsed)
                if e164 not in seen:
                    seen.add(e164)
                    results.append(NormalizedPhoneResult(raw=part, e164=e164, country_code=iso, is_valid_format=True))
                continue
        except phonenumbers.NumberParseException:
            pass

        digits = re.sub(r"\D+", "", part)
        if len(digits) >= 7:
            key = f"raw:{digits}"
            if key not in seen:
                seen.add(key)
                results.append(NormalizedPhoneResult(raw=part, e164=None, country_code=region, is_valid_format=False))
    return results


def classify_email_role(email: str) -> str:
    local = email.split("@", 1)[0].lower()
    if any(k in local for k in ("sales", "deal", "quote", "estimate", "bizdev", "bd", "commercial")):
        return "sales"
    if any(k in local for k in ("support", "help", "care", "service", "desk", "billing")):
        return "support"
    if any(
        local == k or local.startswith(f"{k}.") or local.startswith(f"{k}_")
        for k in ("info", "contact", "hello", "hi", "office", "admin", "mail", "general", "team", "inquiry", "enquiries")
    ):
        return "general"
    return "personal"


def normalize_emails(raw_emails: object) -> list[tuple[str, str]]:
    if not raw_emails:
        return []
    parsed_val = safe_json_loads(raw_emails)
    candidates: list[str] = []
    if isinstance(parsed_val, list):
        candidates = [str(item) for item in parsed_val if item]
    elif isinstance(parsed_val, str):
        candidates = re.split(r"[,;\s\n]+", parsed_val)

    normalized: list[tuple[str, str]] = []
    seen: set[str] = set()
    for cand in candidates:
        c = cand.strip().strip("<>\"'()[]{}").rstrip(".,;:")
        if not c or "@" not in c or c.lower().endswith(IGNORED_EMAIL_EXTENSIONS):
            continue
        try:
            v = validate_email(c, check_deliverability=False)
            email_addr = v.normalized.lower()
            domain = email_addr.split("@", 1)[1]
            if domain in IGNORED_EMAIL_DOMAINS:
                continue
            if email_addr not in seen:
                seen.add(email_addr)
                normalized.append((email_addr, classify_email_role(email_addr)))
        except EmailNotValidError:
            continue
    return normalized


def extract_social_and_messenger_urls(raw_text: object) -> tuple[list[tuple[str, str, str | None]], list[tuple[str, str, str | None]]]:
    socials: list[tuple[str, str, str | None]] = []
    messengers: list[tuple[str, str, str | None]] = []
    if not raw_text:
        return socials, messengers

    parsed = safe_json_loads(raw_text)
    if isinstance(parsed, list):
        blobs = [str(x) for x in parsed if x]
    elif isinstance(parsed, dict):
        blobs = [str(v) for v in parsed.values() if v]
    else:
        blobs = [str(raw_text)]

    seen_urls: set[str] = set()
    for blob in blobs:
        for match in re.findall(r"(?:https?://[^\s,;\"'<>]+|viber://[^\s,;\"'<>]+)", blob, re.IGNORECASE):
            if match.lower().startswith("viber://"):
                norm_v = match.strip()
                if norm_v not in seen_urls:
                    seen_urls.add(norm_v)
                    messengers.append(("viber", norm_v, None))
                continue
            res = normalize_url_and_domain(match)
            if not res.clean_url or res.clean_url in seen_urls:
                continue
            seen_urls.add(res.clean_url)
            if res.is_messenger and res.messenger_platform:
                ident = extract_handle_from_url(res.clean_url, res.messenger_platform)
                messengers.append((res.messenger_platform, res.clean_url, ident))
            elif res.is_social and res.social_platform:
                handle = extract_handle_from_url(res.clean_url, res.social_platform)
                socials.append((res.social_platform, res.clean_url, handle))
    return socials, messengers


def normalize_mapped_record(mapped: dict[str, object], default_category: str | None = None) -> NormalizedCompanyPayload:
    title = clean_company_name(str(mapped.get("title") or ""))
    norm_name = normalize_company_name(title)
    address_res = parse_address(
        str(mapped.get("address") or "") or None,
        mapped.get("complete_address"),
    )

    website_res = normalize_url_and_domain(str(mapped.get("website") or "") or None)
    socials: list[tuple[str, str, str | None]] = []
    messengers: list[tuple[str, str, str | None]] = []

    website_url: str | None = None
    primary_domain: str | None = None
    website_status = "missing"
    has_https: bool | None = None

    if website_res.clean_url:
        if website_res.is_messenger and website_res.messenger_platform:
            ident = extract_handle_from_url(website_res.clean_url, website_res.messenger_platform)
            messengers.append((website_res.messenger_platform, website_res.clean_url, ident))
        elif website_res.is_social and website_res.social_platform:
            handle = extract_handle_from_url(website_res.clean_url, website_res.social_platform)
            socials.append((website_res.social_platform, website_res.clean_url, handle))
        else:
            website_url = website_res.clean_url
            if not website_res.is_shared_directory:
                primary_domain = website_res.domain
            website_status = "unknown"
            has_https = website_url.startswith("https://")

    if mapped.get("social_links"):
        extra_soc, extra_msg = extract_social_and_messenger_urls(mapped.get("social_links"))
        socials.extend(extra_soc)
        messengers.extend(extra_msg)

    phones = normalize_phone(str(mapped.get("phone") or "") or None, default_region=address_res.country_code)
    primary_phone_e164 = next((p.e164 for p in phones if p.e164), None)
    primary_phone_raw = phones[0].raw if phones else (str(mapped.get("phone") or "").strip() or None)

    emails = normalize_emails(mapped.get("emails"))
    primary_email = emails[0][0] if emails else None

    categories: list[str] = []
    raw_cat = str(mapped.get("category") or "").strip()
    if raw_cat:
        for c in re.split(r"[;|]+", raw_cat):
            cleaned_c = re.sub(r"\s+", " ", c).strip()
            if cleaned_c and cleaned_c.lower() not in {x.lower() for x in categories}:
                categories.append(cleaned_c)
    if default_category and default_category.strip():
        dc = default_category.strip()
        if dc.lower() not in {x.lower() for x in categories}:
            categories.append(dc)

    return NormalizedCompanyPayload(
        canonical_name=title,
        normalized_name=norm_name,
        primary_domain=primary_domain,
        website_url=website_url,
        website_status=website_status,
        has_https=has_https,
        primary_phone_e164=primary_phone_e164,
        primary_phone_raw=primary_phone_raw,
        primary_email=primary_email,
        address=address_res,
        categories=categories,
        emails=emails,
        phones=phones,
        social_urls=socials,
        messenger_links=messengers,
    )
