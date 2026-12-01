from dataclasses import dataclass
from sqlalchemy import asc, desc, exists, or_, select

from app.db.models import (
    Category,
    Company,
    CompanyCategory,
    Contact,
    MessagingAccount,
    RawImportRecord,
    SocialProfile,
)


@dataclass
class CompanyFilterParams:
    q: str | None = None
    website_filter: str | None = None  # all, missing, has_website
    email_filter: str | None = None  # all, missing, has_email
    phone_filter: str | None = None  # all, missing, has_phone
    social_filter: str | None = None  # all, has_socials, multi_channel
    category: str | None = None
    country: str | None = None
    min_rating: float | None = None
    min_score: int | None = None
    max_score: int | None = None
    processing_status: str | None = None
    batch_id: str | None = None
    sort_by: str = "created_at"
    sort_dir: str = "desc"


SORT_COLUMN_MAP = {
    "created_at": Company.created_at,
    "canonical_name": Company.canonical_name,
    "lead_score": Company.lead_score,
    "review_rating": Company.review_rating,
    "review_count": Company.review_count,
    "overall_confidence": Company.overall_confidence,
    "last_checked_at": Company.last_checked_at,
}


def build_company_query(params: CompanyFilterParams):
    stmt = select(Company).where(Company.merged_into_id.is_(None))

    if params.q:
        term = f"%{params.q.strip()}%"
        stmt = stmt.where(
            or_(
                Company.canonical_name.ilike(term),
                Company.primary_domain.ilike(term),
                Company.primary_email.ilike(term),
                Company.primary_phone_e164.ilike(term),
                Company.city.ilike(term),
                Company.address_line.ilike(term),
            )
        )

    if params.website_filter == "missing":
        stmt = stmt.where(or_(Company.website_url.is_(None), Company.website_url == ""))
    elif params.website_filter == "has_website":
        stmt = stmt.where(Company.website_url.is_not(None), Company.website_url != "")

    has_email_subq = exists(
        select(Contact.id).where(
            Contact.company_id == Company.id,
            Contact.contact_type == "email",
            Contact.status != "Rejected",
        )
    )
    if params.email_filter == "has_email":
        stmt = stmt.where(or_(Company.primary_email.is_not(None), has_email_subq))
    elif params.email_filter == "missing":
        stmt = stmt.where(Company.primary_email.is_(None), ~has_email_subq)

    has_phone_subq = exists(
        select(Contact.id).where(
            Contact.company_id == Company.id,
            Contact.contact_type == "phone",
            Contact.status != "Rejected",
        )
    )
    if params.phone_filter == "missing":
        stmt = stmt.where(Company.primary_phone_e164.is_(None), Company.primary_phone_raw.is_(None), ~has_phone_subq)
    elif params.phone_filter == "has_phone":
        stmt = stmt.where(or_(Company.primary_phone_e164.is_not(None), has_phone_subq))

    has_social_subq = exists(
        select(SocialProfile.id).where(SocialProfile.company_id == Company.id, SocialProfile.status != "Rejected")
    )
    has_msg_subq = exists(select(MessagingAccount.id).where(MessagingAccount.company_id == Company.id))
    if params.social_filter == "has_socials":
        stmt = stmt.where(has_social_subq)
    elif params.social_filter == "multi_channel":
        stmt = stmt.where(
            or_(Company.primary_email.is_not(None), has_email_subq),
            or_(Company.primary_phone_e164.is_not(None), has_phone_subq),
            or_(has_social_subq, has_msg_subq),
        )

    if params.category:
        cat_subq = exists(
            select(CompanyCategory.company_id)
            .join(Category, Category.id == CompanyCategory.category_id)
            .where(CompanyCategory.company_id == Company.id, Category.name.ilike(f"%{params.category.strip()}%"))
        )
        stmt = stmt.where(cat_subq)

    if params.country:
        stmt = stmt.where(Company.country_code == params.country.strip().upper())

    if params.min_rating is not None:
        stmt = stmt.where(Company.review_rating >= params.min_rating)

    if params.min_score is not None:
        stmt = stmt.where(Company.lead_score >= params.min_score)

    if params.max_score is not None:
        stmt = stmt.where(Company.lead_score <= params.max_score)

    if params.processing_status:
        stmt = stmt.where(Company.processing_status == params.processing_status)

    if params.batch_id:
        import uuid

        try:
            b_uuid = uuid.UUID(params.batch_id)
            batch_subq = exists(
                select(RawImportRecord.id).where(
                    RawImportRecord.company_id == Company.id,
                    RawImportRecord.batch_id == b_uuid,
                )
            )
            stmt = stmt.where(batch_subq)
        except ValueError:
            pass

    sort_col = SORT_COLUMN_MAP.get(params.sort_by, Company.created_at)
    order_fn = asc if params.sort_dir.lower() == "asc" else desc
    return stmt.order_by(order_fn(sort_col))
