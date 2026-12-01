from datetime import datetime, timezone
import uuid

from sqlalchemy import select

from app.core.logging import get_logger
from app.db.models import Company, SearchJob, SearchJobItem
from app.db.session import get_session_factory
from app.services.enrichment import enrich_company
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.workers.tasks.ping_maintenance")
def ping_maintenance() -> dict[str, str]:
    return {"status": "ok", "ts": datetime.now(timezone.utc).isoformat()}


@celery_app.task(bind=True, name="app.workers.tasks.process_enrichment_job", max_retries=3)
def process_enrichment_job(self, job_id: str, session_factory=None) -> dict:
    factory = session_factory or get_session_factory()
    job_uuid = uuid.UUID(job_id)

    with factory() as db:
        job = db.get(SearchJob, job_uuid)
        if not job:
            return {"status": "not_found", "job_id": job_id}
        if job.status in {"paused", "cancelled"}:
            return {"status": job.status, "job_id": job_id}

        job.status = "running"
        if not job.started_at:
            job.started_at = datetime.now(timezone.utc)
        db.commit()

    # Process pending items one-by-one with partial commits & pause/cancel responsiveness
    while True:
        with factory() as db:
            job = db.get(SearchJob, job_uuid)
            if not job:
                return {"status": "not_found"}
            if job.status in {"paused", "cancelled"}:
                logger.info("Job %s halted cleanly with status=%s", job_id, job.status)
                return {
                    "status": job.status,
                    "processed": job.processed_items,
                    "total": job.total_items,
                }

            item = db.scalar(
                select(SearchJobItem)
                .where(SearchJobItem.job_id == job_uuid, SearchJobItem.status == "pending")
                .limit(1)
            )
            if not item:
                job.status = "completed"
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
                return {
                    "status": "completed",
                    "processed": job.processed_items,
                    "succeeded": job.succeeded_items,
                    "failed": job.failed_items,
                }

            item.status = "running"
            item.attempts += 1
            item.started_at = datetime.now(timezone.utc)
            db.commit()

            item_id = item.id
            company_id = item.company_id
            scan_mode = job.job_type
            force_refresh = bool((job.options or {}).get("force_refresh", False))

        # Execute company enrichment in its own transaction scope for partial save isolation
        with factory() as db:
            job = db.get(SearchJob, job_uuid)
            item = db.get(SearchJobItem, item_id)
            if not job or not item:
                break
            try:
                enrich_company(
                    db=db,
                    company_id=company_id,
                    job_id=job_uuid,
                    scan_mode=scan_mode,
                    force_refresh=force_refresh,
                )
                item.status = "completed"
                item.completed_at = datetime.now(timezone.utc)
                item.last_error = None
                job.succeeded_items += 1
                job.processed_items += 1
                db.commit()
            except Exception as exc:
                db.rollback()
                job = db.get(SearchJob, job_uuid)
                item = db.get(SearchJobItem, item_id)
                comp = db.get(Company, company_id)
                err_msg = str(exc)[:500]
                if item:
                    item.status = "failed"
                    item.last_error = err_msg
                    item.completed_at = datetime.now(timezone.utc)
                if comp and comp.processing_status == "scanning":
                    comp.processing_status = "failed"
                if job:
                    job.failed_items += 1
                    job.processed_items += 1
                    job.last_error = err_msg
                db.commit()
                logger.warning("Job %s item %s failed: %s", job_id, company_id, err_msg)
