from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Company,
    Contact,
    ContactSource,
    MessagingAccount,
    SocialProfile,
    VerificationLog,
)
from app.services.discovery.social_messenger import (
    DiscoveredMessengerCandidate,
    DiscoveredSocialCandidate,
)
from app.services.scanner.website_scanner import ExtractedContactCandidate

CONFIDENCE_RANK = {"Low": 1, "Medium": 2, "High": 3}
STATUS_RANK = {"Unverified": 1, "Discovered": 2, "Verified": 3}


def _add_source_if_new(
    db: Session,
    company_id,
    entity_type: str,
    entity_id,
    source_type: str,
    source_url: str | None,
    evidence_snippet: str | None,
) -> None:
    existing = db.scalar(
        select(ContactSource).where(
            ContactSource.entity_type == entity_type,
            ContactSource.entity_id == entity_id,
            ContactSource.source_type == source_type,
            ContactSource.source_url == source_url,
        )
    )
    if not existing:
        db.add(
            ContactSource(
                company_id=company_id,
                entity_type=entity_type,
                entity_id=entity_id,
                source_type=source_type,
                source_url=source_url,
                evidence_snippet=evidence_snippet,
            )
        )


def validate_and_upsert_contacts(
    db: Session,
    company: Company,
    email_candidates: list[ExtractedContactCandidate],
    phone_candidates: list[ExtractedContactCandidate],
    social_candidates: list[DiscoveredSocialCandidate],
    messenger_candidates: list[DiscoveredMessengerCandidate],
    website_verified: bool,
) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    counts = {"emails": 0, "phones": 0, "socials": 0, "messengers": 0}
    company_domain = (company.primary_domain or "").lower()

    # 1. Emails
    for cand in email_candidates:
        email_domain = cand.value_normalized.split("@", 1)[1].lower()
        domain_matches = bool(company_domain and (email_domain == company_domain or email_domain.endswith(f".{company_domain}")))
        if website_verified and domain_matches:
            new_conf, new_status = "High", "Verified"
        elif website_verified:
            new_conf, new_status = "Medium", "Discovered"
        else:
            new_conf, new_status = "Low", "Unverified"

        existing = db.scalar(
            select(Contact).where(
                Contact.company_id == company.id,
                Contact.contact_type == "email",
                Contact.value_normalized == cand.value_normalized,
            )
        )
        if existing:
            existing.last_checked_at = now
            if existing.status not in {"Rejected", "Unavailable"}:
                prev_status = existing.status
                if STATUS_RANK.get(new_status, 0) > STATUS_RANK.get(existing.status, 0):
                    existing.status = new_status
                if CONFIDENCE_RANK.get(new_conf, 0) > CONFIDENCE_RANK.get(existing.confidence, 0):
                    existing.confidence = new_conf
                if existing.status != prev_status:
                    db.add(
                        VerificationLog(
                            company_id=company.id,
                            entity_type="contact",
                            entity_id=existing.id,
                            action="status_changed",
                            previous_value={"status": prev_status},
                            new_value={"status": existing.status, "confidence": existing.confidence},
                            actor="system:validator",
                            notes=f"Re-validated from {cand.source_url}",
                        )
                    )
            _add_source_if_new(db, company.id, "contact", existing.id, "website_scan", cand.source_url, cand.evidence_snippet)
        else:
            row = Contact(
                company_id=company.id,
                contact_type="email",
                role=cand.role,
                value_raw=cand.value_raw,
                value_normalized=cand.value_normalized,
                is_primary=(company.primary_email is None),
                is_from_import=False,
                status=new_status,
                confidence=new_conf,
                discovered_at=now,
                last_checked_at=now,
            )
            db.add(row)
            db.flush()
            _add_source_if_new(db, company.id, "contact", row.id, "website_scan", cand.source_url, cand.evidence_snippet)
            db.add(
                VerificationLog(
                    company_id=company.id,
                    entity_type="contact",
                    entity_id=row.id,
                    action="created",
                    previous_value=None,
                    new_value={"value": row.value_normalized, "status": row.status, "confidence": row.confidence},
                    actor="system:validator",
                    notes=f"Discovered on {cand.source_url}",
                )
            )
            if company.primary_email is None:
                company.primary_email = row.value_normalized
            counts["emails"] += 1

    # 2. Phones (never mark Verified purely because format is valid!)
    for cand in phone_candidates:
        matches_import = bool(company.primary_phone_e164 and cand.value_normalized == company.primary_phone_e164)
        if website_verified and matches_import:
            new_conf, new_status = "High", "Verified"
        elif website_verified:
            new_conf, new_status = "Medium", "Discovered"
        else:
            new_conf, new_status = "Low", "Unverified"

        existing = db.scalar(
            select(Contact).where(
                Contact.company_id == company.id,
                Contact.contact_type == "phone",
                Contact.value_normalized == cand.value_normalized,
            )
        )
        if existing:
            existing.last_checked_at = now
            if existing.status not in {"Rejected", "Unavailable"}:
                if STATUS_RANK.get(new_status, 0) > STATUS_RANK.get(existing.status, 0):
                    existing.status = new_status
                if CONFIDENCE_RANK.get(new_conf, 0) > CONFIDENCE_RANK.get(existing.confidence, 0):
                    existing.confidence = new_conf
            _add_source_if_new(db, company.id, "contact", existing.id, "website_scan", cand.source_url, cand.evidence_snippet)
        else:
            row = Contact(
                company_id=company.id,
                contact_type="phone",
                role="primary" if not company.primary_phone_e164 else "additional",
                value_raw=cand.value_raw,
                value_normalized=cand.value_normalized,
                country_code=cand.country_code,
                is_primary=(company.primary_phone_e164 is None),
                is_from_import=False,
                status=new_status,
                confidence=new_conf,
                discovered_at=now,
                last_checked_at=now,
            )
            db.add(row)
            db.flush()
            _add_source_if_new(db, company.id, "contact", row.id, "website_scan", cand.source_url, cand.evidence_snippet)
            db.add(
                VerificationLog(
                    company_id=company.id,
                    entity_type="contact",
                    entity_id=row.id,
                    action="created",
                    previous_value=None,
                    new_value={"value": row.value_normalized, "status": row.status, "confidence": row.confidence},
                    actor="system:validator",
                    notes=f"Discovered on {cand.source_url}",
                )
            )
            if company.primary_phone_e164 is None and cand.value_normalized.startswith("+"):
                company.primary_phone_e164 = cand.value_normalized
                company.primary_phone_raw = cand.value_raw
            counts["phones"] += 1

    # 3. Social Profiles
    for cand in social_candidates:
        existing = db.scalar(
            select(SocialProfile).where(
                SocialProfile.company_id == company.id,
                SocialProfile.platform == cand.platform,
                SocialProfile.url_normalized == cand.url,
            )
        )
        if existing:
            existing.last_checked_at = now
            if existing.status not in {"Rejected", "Unavailable"}:
                if STATUS_RANK.get(cand.status, 0) > STATUS_RANK.get(existing.status, 0):
                    existing.status = cand.status
                if CONFIDENCE_RANK.get(cand.confidence, 0) > CONFIDENCE_RANK.get(existing.confidence, 0):
                    existing.confidence = cand.confidence
                if cand.is_official:
                    existing.is_official = True
            _add_source_if_new(db, company.id, "social_profile", existing.id, cand.source_type, cand.source_url, cand.evidence_snippet)
        else:
            row = SocialProfile(
                company_id=company.id,
                platform=cand.platform,
                handle=cand.handle,
                url=cand.url,
                url_normalized=cand.url,
                is_official=cand.is_official,
                status=cand.status,
                confidence=cand.confidence,
                discovered_at=now,
                last_checked_at=now,
            )
            db.add(row)
            db.flush()
            _add_source_if_new(db, company.id, "social_profile", row.id, cand.source_type, cand.source_url, cand.evidence_snippet)
            counts["socials"] += 1

    # 4. Messengers (Public Link Found / Link Available / Manual Verification Required)
    for cand in messenger_candidates:
        existing = db.scalar(
            select(MessagingAccount).where(
                MessagingAccount.company_id == company.id,
                MessagingAccount.platform == cand.platform,
                MessagingAccount.link_normalized == cand.public_link,
            )
        )
        if existing:
            existing.last_checked_at = now
            if CONFIDENCE_RANK.get(cand.confidence, 0) > CONFIDENCE_RANK.get(existing.confidence, 0):
                existing.confidence = cand.confidence
            _add_source_if_new(
                db, company.id, "messaging_account", existing.id, cand.source_type, cand.source_url, cand.evidence_snippet
            )
        else:
            row = MessagingAccount(
                company_id=company.id,
                platform=cand.platform,
                public_link=cand.public_link,
                link_normalized=cand.public_link,
                identifier=cand.identifier,
                status=cand.status,
                confidence=cand.confidence,
                discovered_at=now,
                last_checked_at=now,
            )
            db.add(row)
            db.flush()
            _add_source_if_new(
                db, company.id, "messaging_account", row.id, cand.source_type, cand.source_url, cand.evidence_snippet
            )
            counts["messengers"] += 1

    # Update company overall confidence based on verified contacts / website
    all_contacts = list(db.scalars(select(Contact).where(Contact.company_id == company.id)))
    if any(c.status == "Verified" and c.confidence == "High" for c in all_contacts) or (
        website_verified and company.primary_domain
    ):
        company.overall_confidence = "High"
    elif all_contacts or company.website_url or company.place_id:
        company.overall_confidence = "Medium"
    else:
        company.overall_confidence = "Low"

    company.last_checked_at = now
    db.commit()
    return counts
