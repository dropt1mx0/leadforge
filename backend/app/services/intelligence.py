from sqlalchemy import desc, select
from sqlalchemy.orm import Session
import httpx

from app.db.models import (
    AppSetting,
    Category,
    Company,
    CompanyCategory,
    Contact,
    MessagingAccount,
    SocialProfile,
    WebsiteScan,
)
from app.db.seed import DEFAULT_SCORING_WEIGHTS
from app.services.ai.providers import AIAnalysisOutput, resolve_ai_provider
from app.services.api_safety import APISafetyError, APISafetyManager


def compute_lead_score(db: Session, company: Company) -> dict:
    setting = db.get(AppSetting, "scoring_weights")
    weights = {**DEFAULT_SCORING_WEIGHTS, **(setting.value if setting and isinstance(setting.value, dict) else {})}

    latest_scan = db.scalar(
        select(WebsiteScan).where(WebsiteScan.company_id == company.id).order_by(desc(WebsiteScan.scanned_at))
    )
    contacts = list(db.scalars(select(Contact).where(Contact.company_id == company.id, Contact.status != "Rejected")))
    socials = list(db.scalars(select(SocialProfile).where(SocialProfile.company_id == company.id, SocialProfile.status != "Rejected")))

    has_website = bool(company.website_url)
    has_verified_or_discovered_email = any(
        c.contact_type == "email" and c.status in {"Verified", "Discovered"} for c in contacts
    )
    has_public_phone = bool(company.primary_phone_e164) or any(c.contact_type == "phone" for c in contacts)
    has_active_socials = len(socials) > 0
    has_active_business = bool(
        (company.review_count and company.review_count >= 5) or company.open_hours or company.owner_info
    )

    signals: list[dict] = []

    def add_signal(key: str, label: str, triggered: bool, reason: str) -> None:
        pts = int(weights.get(key, 0)) if triggered else 0
        signals.append({"key": key, "label": label, "triggered": triggered, "points": pts, "reason": reason})

    add_signal(
        "no_website",
        "No official website",
        not has_website,
        "Company has no website URL recorded" if not has_website else "Website URL is present",
    )

    unreachable = bool(has_website and ((latest_scan and not latest_scan.is_reachable) or company.website_status == "unreachable"))
    add_signal(
        "website_unreachable",
        "Website unreachable",
        unreachable,
        "Target website could not be reached" if unreachable else "Not triggered",
    )

    no_https = bool(has_website and latest_scan and latest_scan.is_reachable and not latest_scan.uses_https)
    add_signal(
        "website_no_https",
        "Website lacks HTTPS",
        no_https,
        "Site served over unencrypted HTTP" if no_https else "Not triggered",
    )

    outdated = bool(has_website and latest_scan and latest_scan.is_reachable and latest_scan.appears_outdated)
    add_signal(
        "website_outdated",
        "Website appears outdated",
        outdated,
        "Missing mobile viewport, legacy tags, or old copyright marker" if outdated else "Not triggered",
    )

    no_form = bool(has_website and latest_scan and latest_scan.is_reachable and not latest_scan.has_contact_form)
    add_signal(
        "no_contact_form",
        "No contact form detected",
        no_form,
        "Reachable website lacks a detectable lead/contact form" if no_form else "Not triggered",
    )

    no_services = bool(has_website and latest_scan and latest_scan.is_reachable and not latest_scan.has_services_page)
    add_signal(
        "no_services_page",
        "No dedicated services page",
        no_services,
        "No dedicated services/solutions page detected" if no_services else "Not triggered",
    )

    add_signal(
        "verified_email",
        "Verified or discovered public email",
        has_verified_or_discovered_email,
        "Direct public email found" if has_verified_or_discovered_email else "No verified/discovered email yet",
    )

    add_signal(
        "public_phone",
        "Public phone number available",
        has_public_phone,
        "Public phone number available" if has_public_phone else "No phone recorded",
    )

    add_signal(
        "active_socials",
        "Active social media presence",
        has_active_socials,
        f"{len(socials)} social profile(s) linked" if has_active_socials else "No social profiles linked",
    )

    add_signal(
        "active_business_signals",
        "Active business signals",
        has_active_business,
        f"Reviews={company.review_count or 0}, hours/owner metadata present" if has_active_business else "Minimal activity metadata",
    )

    raw_total = sum(s["points"] for s in signals)
    total_score = max(0, min(100, raw_total))
    breakdown = {
        "total_score": total_score,
        "raw_total": raw_total,
        "disclaimer": (
            "Lead Score reflects public online-presence gaps and outreach contactability signals, "
            "not objective financial standing or creditworthiness."
        ),
        "signals": signals,
    }
    company.lead_score = total_score
    company.score_breakdown = breakdown
    return breakdown


def build_deterministic_analysis(
    company: Company,
    categories: list[str],
    latest_scan: WebsiteScan | None,
    contacts: list[Contact],
    socials: list[SocialProfile],
    messengers: list[MessagingAccount],
    breakdown: dict,
) -> AIAnalysisOutput:
    cat_label = ", ".join(categories) if categories else "General B2B / Local Business"
    loc_label = ", ".join(p for p in [company.city, company.state, company.country_code] if p) or "Unknown location"

    website_needs: list[str] = []
    recommendations: list[str] = []

    if not company.website_url:
        website_needs.append("No official website recorded on company profile.")
        recommendations.append("Propose a modern mobile-first business website with clear service offerings and lead capture.")
    elif latest_scan and not latest_scan.is_reachable:
        website_needs.append(f"Recorded website ({company.website_url}) appears unreachable ({latest_scan.error_message or 'HTTP error'}).")
        recommendations.append("Audit hosting/DNS availability and restore an accessible landing experience.")
    elif latest_scan:
        if not latest_scan.uses_https:
            website_needs.append("Website does not enforce HTTPS.")
            recommendations.append("Enable TLS/HTTPS certificate and automatic HTTP-to-HTTPS redirect.")
        if not latest_scan.has_contact_form:
            website_needs.append("No contact or quote-request form detected on crawled pages.")
            recommendations.append("Add an above-the-fold inquiry form on homepage and contact page.")
        if not latest_scan.has_services_page:
            website_needs.append("No dedicated Services page identified.")
            recommendations.append("Create structured service pages targeting core customer inquiries.")
        if latest_scan.appears_outdated:
            website_needs.append("Website signals potential outdated markup or missing responsive viewport.")
            recommendations.append("Modernize layout responsiveness and page speed.")

    if not any(c.contact_type == "email" for c in contacts):
        recommendations.append("Publish a dedicated business contact email (e.g., info@ or sales@) on the website.")
    if not socials:
        recommendations.append("Establish and link official business social profiles from the main site.")

    triggered = [f"{s['label']} (+{s['points']})" for s in breakdown["signals"] if s["triggered"]]
    email_count = sum(1 for c in contacts if c.contact_type == "email")
    phone_count = sum(1 for c in contacts if c.contact_type == "phone")

    summary = (
        f"{company.canonical_name} operates in {cat_label} ({loc_label}). "
        f"Current record holds {email_count} email(s), {phone_count} phone(s), "
        f"{len(socials)} social profile(s), and {len(messengers)} public messenger link(s)."
    )
    if company.review_rating and company.review_count:
        summary += f" Public rating: {company.review_rating:.1f} across {company.review_count} reviews."

    return AIAnalysisOutput(
        provider="deterministic_fallback",
        ai_configured=False,
        business_focus=cat_label,
        summary=summary,
        website_needs=website_needs or ["Core website presence checks passed."],
        recommendations=recommendations or ["Maintain consistent contact verification and review engagement."],
        score_explanation=(
            f"Score {breakdown['total_score']}/100 driven by: {', '.join(triggered) if triggered else 'no triggered signals'}."
        ),
    )


def analyze_company_intelligence(
    db: Session,
    company: Company,
    safety: APISafetyManager | None = None,
    use_ai: bool = True,
    http_client: httpx.Client | None = None,
) -> dict:
    breakdown = compute_lead_score(db, company)
    categories = list(
        db.scalars(
            select(Category.name)
            .join(CompanyCategory, CompanyCategory.category_id == Category.id)
            .where(CompanyCategory.company_id == company.id)
        )
    )
    latest_scan = db.scalar(
        select(WebsiteScan).where(WebsiteScan.company_id == company.id).order_by(desc(WebsiteScan.scanned_at))
    )
    contacts = list(db.scalars(select(Contact).where(Contact.company_id == company.id, Contact.status != "Rejected")))
    socials = list(db.scalars(select(SocialProfile).where(SocialProfile.company_id == company.id, SocialProfile.status != "Rejected")))
    messengers = list(db.scalars(select(MessagingAccount).where(MessagingAccount.company_id == company.id)))

    analysis: AIAnalysisOutput | None = None
    ai_warning: str | None = None

    if use_ai and safety is not None:
        provider = resolve_ai_provider(db, safety, http_client=http_client)
        if provider is not None:
            context = {
                "name": company.canonical_name,
                "categories": categories,
                "city": company.city,
                "country": company.country_code,
                "descriptions": company.descriptions,
                "review_count": company.review_count,
                "review_rating": company.review_rating,
                "website_url": company.website_url,
                "website_status": company.website_status,
                "website_scan": {
                    "is_reachable": latest_scan.is_reachable,
                    "uses_https": latest_scan.uses_https,
                    "has_contact_page": latest_scan.has_contact_page,
                    "has_about_page": latest_scan.has_about_page,
                    "has_services_page": latest_scan.has_services_page,
                    "has_contact_form": latest_scan.has_contact_form,
                    "appears_outdated": latest_scan.appears_outdated,
                    "page_title": latest_scan.page_title,
                }
                if latest_scan
                else None,
                "contacts_count": len(contacts),
                "social_platforms": [s.platform for s in socials],
                "messenger_platforms": [m.platform for m in messengers],
                "score_breakdown": breakdown,
                "known_urls": [company.website_url, *(s.url for s in socials), *(m.public_link for m in messengers)],
                "known_emails": [c.value_normalized for c in contacts if c.contact_type == "email"],
            }
            try:
                analysis = provider.analyze(context)
            except APISafetyError as exc:
                ai_warning = str(exc)
            except Exception as exc:
                ai_warning = f"AI analysis fallback used: {exc}"

    if analysis is None:
        analysis = build_deterministic_analysis(
            company, categories, latest_scan, contacts, socials, messengers, breakdown
        )

    company.ai_summary = analysis.summary
    company.ai_analysis = {
        "provider": analysis.provider,
        "ai_configured": analysis.ai_configured,
        "business_focus": analysis.business_focus,
        "website_needs": analysis.website_needs,
        "recommendations": analysis.recommendations,
        "score_explanation": analysis.score_explanation,
        "warning": ai_warning,
    }
    db.commit()
    return {"score": breakdown, "analysis": company.ai_analysis}
