from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import (
    ApiUsageLog,
    Company,
    Contact,
    DedupCandidate,
    ImportBatch,
    MessagingAccount,
    RawImportRecord,
    SearchJob,
    SocialProfile,
    User,
)
from app.db.session import get_db

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary")
def dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    active = Company.merged_into_id.is_(None)

    total_raw_records = db.scalar(select(func.count()).select_from(RawImportRecord)) or 0
    unique_companies = db.scalar(select(func.count()).select_from(Company).where(active)) or 0
    companies_without_website = (
        db.scalar(
            select(func.count())
            .select_from(Company)
            .where(active, or_(Company.website_url.is_(None), Company.website_url == ""))
        )
        or 0
    )
    discovered_websites = (
        db.scalar(
            select(func.count())
            .select_from(Company)
            .where(active, Company.website_status.in_(["reachable", "discovered", "redirected"]))
        )
        or 0
    )
    discovered_emails = (
        db.scalar(
            select(func.count())
            .select_from(Contact)
            .where(Contact.contact_type == "email", Contact.status != "Rejected")
        )
        or 0
    )
    discovered_phones = (
        db.scalar(
            select(func.count())
            .select_from(Contact)
            .where(Contact.contact_type == "phone", Contact.status != "Rejected")
        )
        or 0
    )
    discovered_socials = (
        db.scalar(select(func.count()).select_from(SocialProfile).where(SocialProfile.status != "Rejected")) or 0
    )
    discovered_messengers = db.scalar(select(func.count()).select_from(MessagingAccount)) or 0

    processed_companies = (
        db.scalar(select(func.count()).select_from(Company).where(active, Company.processing_status == "enriched")) or 0
    )
    queued_companies = (
        db.scalar(
            select(func.count())
            .select_from(Company)
            .where(active, Company.processing_status.in_(["queued", "scanning"]))
        )
        or 0
    )
    failed_companies = (
        db.scalar(select(func.count()).select_from(Company).where(active, Company.processing_status == "failed")) or 0
    )
    pending_dedup = (
        db.scalar(select(func.count()).select_from(DedupCandidate).where(DedupCandidate.status == "pending")) or 0
    )

    recent_batches = [
        {
            "id": str(b.id),
            "name": b.name,
            "default_category": b.default_category,
            "total_records": b.total_records,
            "unique_companies": b.unique_companies,
            "duplicate_records": b.duplicate_records,
            "contacts_found": b.contacts_found,
            "status": b.status,
            "created_at": b.created_at.isoformat(),
        }
        for b in db.scalars(select(ImportBatch).order_by(desc(ImportBatch.created_at)).limit(8))
    ]

    recent_jobs = [
        {
            "id": str(j.id),
            "job_type": j.job_type,
            "status": j.status,
            "total_items": j.total_items,
            "processed_items": j.processed_items,
            "succeeded_items": j.succeeded_items,
            "failed_items": j.failed_items,
            "created_at": j.created_at.isoformat(),
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }
        for j in db.scalars(select(SearchJob).order_by(desc(SearchJob.created_at)).limit(8))
    ]

    month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    api_requests_month = (
        db.scalar(
            select(func.count()).select_from(ApiUsageLog).where(ApiUsageLog.created_at >= month_start)
        )
        or 0
    )
    api_cost_month = (
        db.scalar(
            select(func.coalesce(func.sum(ApiUsageLog.estimated_cost_usd), 0)).where(
                ApiUsageLog.created_at >= month_start
            )
        )
        or Decimal("0")
    )

    return {
        "kpis": {
            "total_companies": total_raw_records,
            "unique_companies": unique_companies,
            "companies_without_website": companies_without_website,
            "discovered_websites": discovered_websites,
            "discovered_emails": discovered_emails,
            "discovered_phones": discovered_phones,
            "discovered_socials": discovered_socials,
            "discovered_messengers": discovered_messengers,
            "processed_companies": processed_companies,
            "queued_companies": queued_companies,
            "failed_companies": failed_companies,
            "pending_dedup_candidates": pending_dedup,
        },
        "recent_batches": recent_batches,
        "recent_jobs": recent_jobs,
        "api_usage": {
            "requests_this_month": api_requests_month,
            "estimated_cost_usd_this_month": float(api_cost_month),
        },
    }
