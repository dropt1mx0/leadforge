from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.logging import get_logger
from app.db.models import ApiUsageLog, Company, RawImportRecord, SearchJob, SearchJobItem, User
from app.db.session import get_db
from app.workers.tasks import process_enrichment_job

logger = get_logger(__name__)
router = APIRouter(prefix="/jobs", tags=["jobs"])


class CreateScanJobRequest(BaseModel):
    job_type: str = Field(
        default="deep_scan",
        pattern="^(deep_scan|refresh_scan|quick_scan|manual_scan|bulk_scan)$",
    )
    company_ids: list[uuid.UUID] | None = None
    batch_id: uuid.UUID | None = None
    only_unprocessed: bool = False
    force_refresh: bool = False


def _dispatch_celery_job(job: SearchJob, db: Session) -> bool:
    try:
        async_res = process_enrichment_job.delay(str(job.id))
        job.celery_task_id = async_res.id
        db.commit()
        return True
    except Exception as exc:
        logger.warning("Celery dispatch failed for job %s: %s", job.id, exc)
        job.last_error = f"Queue dispatch warning: {exc}"
        db.commit()
        return False


def _serialize_job(job: SearchJob) -> dict:
    return {
        "id": str(job.id),
        "job_type": job.job_type,
        "status": job.status,
        "celery_task_id": job.celery_task_id,
        "total_items": job.total_items,
        "processed_items": job.processed_items,
        "succeeded_items": job.succeeded_items,
        "failed_items": job.failed_items,
        "skipped_items": job.skipped_items,
        "options": job.options,
        "last_error": job.last_error,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "paused_at": job.paused_at.isoformat() if job.paused_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "created_at": job.created_at.isoformat(),
    }


@router.post("/scan", status_code=status.HTTP_201_CREATED)
def create_scan_job(
    payload: CreateScanJobRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    stmt = select(Company).where(Company.merged_into_id.is_(None))
    if payload.company_ids:
        stmt = stmt.where(Company.id.in_(payload.company_ids))
    elif payload.batch_id:
        stmt = stmt.where(
            Company.id.in_(
                select(RawImportRecord.company_id).where(
                    RawImportRecord.batch_id == payload.batch_id,
                    RawImportRecord.company_id.is_not(None),
                )
            )
        )
    if payload.only_unprocessed:
        stmt = stmt.where(Company.processing_status.in_(["imported", "failed"]))

    target_companies = list(db.scalars(stmt.limit(5000)))
    if not target_companies:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No matching companies to scan")

    job = SearchJob(
        user_id=current_user.id,
        job_type=payload.job_type,
        status="queued",
        total_items=len(target_companies),
        options={"force_refresh": payload.force_refresh, "only_unprocessed": payload.only_unprocessed},
    )
    db.add(job)
    db.flush()

    for comp in target_companies:
        comp.processing_status = "queued"
        db.add(SearchJobItem(job_id=job.id, company_id=comp.id, status="pending"))

    db.commit()
    db.refresh(job)
    dispatched = _dispatch_celery_job(job, db)
    res = _serialize_job(job)
    res["dispatched"] = dispatched
    return res


@router.get("")
def list_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    jobs = [_serialize_job(j) for j in db.scalars(select(SearchJob).order_by(desc(SearchJob.created_at)).limit(50))]

    recent_items = []
    rows = db.execute(
        select(SearchJobItem, Company.canonical_name)
        .join(Company, Company.id == SearchJobItem.company_id)
        .order_by(desc(SearchJobItem.completed_at), desc(SearchJobItem.started_at))
        .limit(25)
    ).all()
    for item, comp_name in rows:
        recent_items.append(
            {
                "id": str(item.id),
                "job_id": str(item.job_id),
                "company_id": str(item.company_id),
                "company_name": comp_name,
                "status": item.status,
                "attempts": item.attempts,
                "last_error": item.last_error,
                "started_at": item.started_at.isoformat() if item.started_at else None,
                "completed_at": item.completed_at.isoformat() if item.completed_at else None,
            }
        )

    usage_rows = db.execute(
        select(
            ApiUsageLog.provider_key,
            func.count(ApiUsageLog.id),
            func.coalesce(func.sum(ApiUsageLog.estimated_cost_usd), 0),
        ).group_by(ApiUsageLog.provider_key)
    ).all()
    api_summary = [
        {"provider_key": p, "requests": int(cnt), "estimated_cost_usd": float(cost or Decimal("0"))}
        for p, cnt, cost in usage_rows
    ]

    total_processed = db.scalar(select(func.coalesce(func.sum(SearchJob.processed_items), 0))) or 0
    total_pending = db.scalar(select(func.count()).select_from(SearchJobItem).where(SearchJobItem.status == "pending")) or 0
    total_failed = db.scalar(select(func.count()).select_from(SearchJobItem).where(SearchJobItem.status == "failed")) or 0

    return {
        "jobs": jobs,
        "recent_operations": recent_items,
        "api_summary": api_summary,
        "totals": {
            "processed": int(total_processed),
            "pending": int(total_pending),
            "failed": int(total_failed),
        },
    }


@router.get("/{job_id}")
def get_job_detail(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    job = db.get(SearchJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    items = db.execute(
        select(SearchJobItem, Company.canonical_name)
        .join(Company, Company.id == SearchJobItem.company_id)
        .where(SearchJobItem.job_id == job.id)
        .limit(200)
    ).all()
    data = _serialize_job(job)
    data["items"] = [
        {
            "id": str(item.id),
            "company_id": str(item.company_id),
            "company_name": name,
            "status": item.status,
            "attempts": item.attempts,
            "last_error": item.last_error,
            "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        }
        for item, name in items
    ]
    return data


@router.post("/{job_id}/pause")
def pause_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    job = db.get(SearchJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot pause job in status '{job.status}'")
    job.status = "paused"
    job.paused_at = datetime.now(timezone.utc)
    db.commit()
    return _serialize_job(job)


@router.post("/{job_id}/resume")
def resume_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    job = db.get(SearchJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot resume job in status '{job.status}'")
    job.status = "queued"
    job.paused_at = None
    db.commit()
    _dispatch_celery_job(job, db)
    return _serialize_job(job)


@router.post("/{job_id}/retry-failed")
def retry_failed_job_items(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    job = db.get(SearchJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    failed_items = list(
        db.scalars(select(SearchJobItem).where(SearchJobItem.job_id == job.id, SearchJobItem.status == "failed"))
    )
    if not failed_items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No failed items to retry")

    for item in failed_items:
        item.status = "pending"
        item.last_error = None
        comp = db.get(Company, item.company_id)
        if comp:
            comp.processing_status = "queued"

    job.processed_items = max(0, job.processed_items - len(failed_items))
    job.failed_items = 0
    job.status = "queued"
    job.completed_at = None
    db.commit()
    _dispatch_celery_job(job, db)
    return _serialize_job(job)


@router.post("/{job_id}/cancel")
def cancel_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    job = db.get(SearchJob, job_id)
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.status == "completed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Job already completed")
    job.status = "cancelled"
    job.completed_at = datetime.now(timezone.utc)
    for item in db.scalars(select(SearchJobItem).where(SearchJobItem.job_id == job.id, SearchJobItem.status == "pending")):
        item.status = "skipped"
    db.commit()
    return _serialize_job(job)
