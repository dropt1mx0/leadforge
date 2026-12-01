from datetime import datetime, timezone
from difflib import SequenceMatcher
import re
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Category,
    Company,
    CompanyCategory,
    Contact,
    ContactSource,
    DedupCandidate,
    MessagingAccount,
    RawImportRecord,
    SearchJobItem,
    SearchResult,
    SocialProfile,
    VerificationLog,
    WebsiteScan,
)
from app.services.normalizer import NormalizedCompanyPayload


def slugify_category(name: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", name.lower(), flags=re.UNICODE)
    return re.sub(r"[-\s]+", "-", slug).strip("-") or "uncategorized"


def _name_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def find_dedup_match(
    db: Session,
    norm: NormalizedCompanyPayload,
    place_id: str | None = None,
    cid: str | None = None,
) -> tuple[Company | None, list[str], list[tuple[Company, str, list[str]]]]:
    """
    Returns:
      - high_confidence_target: existing Company to auto-merge into, or None
      - high_confidence_reasons: list of matching rules
      - candidate_suggestions: list of (company, confidence, reasons) for manual merge queue
    """
    active = Company.merged_into_id.is_(None)

    if place_id:
        match = db.scalar(select(Company).where(active, Company.place_id == place_id))
        if match:
            return match, ["place_id_exact"], []

    if cid:
        match = db.scalar(select(Company).where(active, Company.cid == cid))
        if match:
            return match, ["cid_exact"], []

    if norm.primary_domain:
        domain_matches = list(db.scalars(select(Company).where(active, Company.primary_domain == norm.primary_domain)))
        for cand in domain_matches:
            sim = _name_similarity(norm.normalized_name, cand.normalized_name)
            same_city = (
                bool(norm.address.city and cand.city)
                and norm.address.city.lower() == cand.city.lower()
            )
            if sim >= 0.55 or same_city or not cand.city:
                return cand, ["domain_exact"], []

    for platform, url_norm, _ in norm.social_urls:
        soc = db.scalar(
            select(SocialProfile)
            .join(Company, SocialProfile.company_id == Company.id)
            .where(
                Company.merged_into_id.is_(None),
                SocialProfile.platform == platform,
                SocialProfile.url_normalized == url_norm,
            )
        )
        if soc:
            target = db.get(Company, soc.company_id)
            if target:
                return target, ["social_profile_exact"], []

    if norm.normalized_name and norm.address.normalized_address:
        addr_candidates = list(
            db.scalars(
                select(Company).where(
                    active,
                    Company.normalized_name == norm.normalized_name,
                    Company.normalized_address.is_not(None),
                )
            )
        )
        for cand in addr_candidates:
            if cand.normalized_address == norm.address.normalized_address or (
                _name_similarity(cand.normalized_address or "", norm.address.normalized_address) >= 0.85
            ):
                return cand, ["name_and_address_exact"], []

    suggestions: list[tuple[Company, str, list[str]]] = []

    if norm.primary_phone_e164:
        phone_matches = list(
            db.scalars(select(Company).where(active, Company.primary_phone_e164 == norm.primary_phone_e164))
        )
        for cand in phone_matches:
            sim = _name_similarity(norm.normalized_name, cand.normalized_name)
            same_city = bool(norm.address.city and cand.city and norm.address.city.lower() == cand.city.lower())
            # TZ Rule: Do NOT auto-merge solely on phone match without corroborating confirmation.
            same_addr = bool(
                norm.address.normalized_address
                and cand.normalized_address
                and _name_similarity(norm.address.normalized_address, cand.normalized_address) >= 0.7
            )
            if sim >= 0.78 and (same_city or same_addr):
                return cand, ["phone_exact", "name_and_location_corroborated"], []
            suggestions.append((cand, "Medium", ["phone_exact_only"]))

    if norm.normalized_name and norm.address.city and not suggestions:
        city_matches = list(
            db.scalars(
                select(Company).where(
                    active,
                    Company.city.ilike(norm.address.city),
                ).limit(50)
            )
        )
        for cand in city_matches:
            if _name_similarity(norm.normalized_name, cand.normalized_name) >= 0.88:
                suggestions.append((cand, "Medium", ["similar_name_same_city"]))

    return None, [], suggestions


def ensure_company_categories(db: Session, company: Company, category_names: list[str]) -> None:
    existing_ids = {
        row.category_id
        for row in db.scalars(select(CompanyCategory).where(CompanyCategory.company_id == company.id))
    }
    has_primary = bool(
        db.scalar(
            select(CompanyCategory).where(CompanyCategory.company_id == company.id, CompanyCategory.is_primary.is_(True))
        )
    )
    for idx, cat_name in enumerate(category_names):
        slug = slugify_category(cat_name)
        cat = db.scalar(select(Category).where(Category.slug == slug))
        if not cat:
            cat = Category(name=cat_name, slug=slug)
            db.add(cat)
            db.flush()
        if cat.id not in existing_ids:
            db.add(
                CompanyCategory(
                    company_id=company.id,
                    category_id=cat.id,
                    is_primary=(not has_primary and idx == 0),
                )
            )
            existing_ids.add(cat.id)
            if not has_primary and idx == 0:
                has_primary = True


def record_dedup_suggestions(
    db: Session,
    company: Company,
    suggestions: list[tuple[Company, str, list[str]]],
) -> None:
    for other, confidence, reasons in suggestions:
        if other.id == company.id:
            continue
        a_id, b_id = (company.id, other.id) if str(company.id) < str(other.id) else (other.id, company.id)
        existing = db.scalar(
            select(DedupCandidate).where(DedupCandidate.company_a_id == a_id, DedupCandidate.company_b_id == b_id)
        )
        if not existing:
            db.add(
                DedupCandidate(
                    company_a_id=a_id,
                    company_b_id=b_id,
                    confidence=confidence,
                    match_reasons=reasons,
                    status="pending",
                )
            )


def merge_companies(
    db: Session,
    target_id: uuid.UUID,
    source_ids: list[uuid.UUID],
    actor: str = "system:dedup",
) -> Company:
    target = db.get(Company, target_id)
    if not target or target.merged_into_id is not None:
        raise ValueError("Target company not found or already merged")

    for src_id in source_ids:
        if src_id == target.id:
            continue
        src = db.get(Company, src_id)
        if not src or src.merged_into_id is not None:
            continue

        # Preserve missing normalized attributes onto target
        for field in (
            "primary_domain",
            "website_url",
            "primary_phone_e164",
            "primary_phone_raw",
            "primary_email",
            "address_line",
            "normalized_address",
            "city",
            "state",
            "postal_code",
            "country_code",
            "latitude",
            "longitude",
            "place_id",
            "cid",
            "data_id",
            "plus_code",
            "google_maps_url",
            "timezone",
            "price_range",
            "descriptions",
        ):
            if getattr(target, field) is None and getattr(src, field) is not None:
                setattr(target, field, getattr(src, field))

        if src.review_count and (target.review_count is None or src.review_count > target.review_count):
            target.review_count = src.review_count
            target.review_rating = src.review_rating

        # Re-link raw import records (zero loss)
        for rec in db.scalars(select(RawImportRecord).where(RawImportRecord.company_id == src.id)):
            rec.company_id = target.id

        # Merge categories
        existing_cat_ids = {
            cc.category_id for cc in db.scalars(select(CompanyCategory).where(CompanyCategory.company_id == target.id))
        }
        for cc in list(db.scalars(select(CompanyCategory).where(CompanyCategory.company_id == src.id))):
            if cc.category_id not in existing_cat_ids:
                db.add(CompanyCategory(company_id=target.id, category_id=cc.category_id, is_primary=False))
                existing_cat_ids.add(cc.category_id)
            db.delete(cc)

        # Merge contacts without duplicating
        existing_contacts = {
            (c.contact_type, c.value_normalized)
            for c in db.scalars(select(Contact).where(Contact.company_id == target.id))
        }
        for c in list(db.scalars(select(Contact).where(Contact.company_id == src.id))):
            key = (c.contact_type, c.value_normalized)
            if key not in existing_contacts:
                c.company_id = target.id
                existing_contacts.add(key)
            else:
                db.delete(c)

        # Merge social profiles without duplicating
        existing_socials = {
            (s.platform, s.url_normalized)
            for s in db.scalars(select(SocialProfile).where(SocialProfile.company_id == target.id))
        }
        for s in list(db.scalars(select(SocialProfile).where(SocialProfile.company_id == src.id))):
            key = (s.platform, s.url_normalized)
            if key not in existing_socials:
                s.company_id = target.id
                existing_socials.add(key)
            else:
                db.delete(s)

        # Merge messaging accounts without duplicating
        existing_msgs = {
            (m.platform, m.link_normalized)
            for m in db.scalars(select(MessagingAccount).where(MessagingAccount.company_id == target.id))
        }
        for m in list(db.scalars(select(MessagingAccount).where(MessagingAccount.company_id == src.id))):
            key = (m.platform, m.link_normalized)
            if key not in existing_msgs:
                m.company_id = target.id
                existing_msgs.add(key)
            else:
                db.delete(m)

        # Re-link scans, sources, search results, job items
        for scan in db.scalars(select(WebsiteScan).where(WebsiteScan.company_id == src.id)):
            scan.company_id = target.id
        for cs in db.scalars(select(ContactSource).where(ContactSource.company_id == src.id)):
            cs.company_id = target.id
        for sr in db.scalars(select(SearchResult).where(SearchResult.company_id == src.id)):
            sr.company_id = target.id
        for ji in list(db.scalars(select(SearchJobItem).where(SearchJobItem.company_id == src.id))):
            dup = db.scalar(
                select(SearchJobItem).where(SearchJobItem.job_id == ji.job_id, SearchJobItem.company_id == target.id)
            )
            if dup:
                db.delete(ji)
            else:
                ji.company_id = target.id

        src.merged_into_id = target.id
        src.processing_status = "merged"

        # Mark any pending dedup candidates referencing src as approved
        for cand in db.scalars(
            select(DedupCandidate).where(
                DedupCandidate.status == "pending",
                or_(DedupCandidate.company_a_id == src.id, DedupCandidate.company_b_id == src.id),
            )
        ):
            cand.status = "approved"
            cand.reviewed_at = datetime.now(timezone.utc)

        db.add(
            VerificationLog(
                company_id=target.id,
                entity_type="company",
                entity_id=target.id,
                action="merged",
                previous_value={"merged_source_id": str(src.id), "merged_source_name": src.canonical_name},
                new_value={"target_id": str(target.id), "target_name": target.canonical_name},
                actor=actor,
                notes=f"Merged {src.canonical_name} into {target.canonical_name}",
            )
        )

    db.commit()
    db.refresh(target)
    return target
