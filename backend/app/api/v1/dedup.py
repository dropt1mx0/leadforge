import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import Company, DedupCandidate, User
from app.db.session import get_db
from app.services.deduplicator import merge_companies

router = APIRouter(prefix="/dedup", tags=["dedup"])


class CompanySnapshot(BaseModel):
    id: str
    canonical_name: str
    primary_domain: str | None
    website_url: str | None
    primary_phone_e164: str | None
    primary_email: str | None
    address_line: str | None
    city: str | None
    country_code: str | None
    place_id: str | None
    cid: str | None


class DedupCandidateResponse(BaseModel):
    id: str
    confidence: str
    match_reasons: list[str]
    status: str
    created_at: datetime
    company_a: CompanySnapshot
    company_b: CompanySnapshot


class ManualMergeRequest(BaseModel):
    target_company_id: uuid.UUID
    source_company_ids: list[uuid.UUID] = Field(min_length=1)


def _snapshot(c: Company) -> CompanySnapshot:
    return CompanySnapshot(
        id=str(c.id),
        canonical_name=c.canonical_name,
        primary_domain=c.primary_domain,
        website_url=c.website_url,
        primary_phone_e164=c.primary_phone_e164,
        primary_email=c.primary_email,
        address_line=c.address_line,
        city=c.city,
        country_code=c.country_code,
        place_id=c.place_id,
        cid=c.cid,
    )


@router.get("/candidates", response_model=list[DedupCandidateResponse])
def list_dedup_candidates(
    status_filter: str = Query(default="pending", alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DedupCandidateResponse]:
    rows = db.scalars(
        select(DedupCandidate)
        .where(DedupCandidate.status == status_filter)
        .order_by(desc(DedupCandidate.created_at))
        .limit(100)
    )
    results: list[DedupCandidateResponse] = []
    for row in rows:
        comp_a = db.get(Company, row.company_a_id)
        comp_b = db.get(Company, row.company_b_id)
        if not comp_a or not comp_b or comp_a.merged_into_id or comp_b.merged_into_id:
            continue
        results.append(
            DedupCandidateResponse(
                id=str(row.id),
                confidence=row.confidence,
                match_reasons=row.match_reasons or [],
                status=row.status,
                created_at=row.created_at,
                company_a=_snapshot(comp_a),
                company_b=_snapshot(comp_b),
            )
        )
    return results


@router.post("/candidates/{candidate_id}/approve")
def approve_dedup_candidate(
    candidate_id: uuid.UUID,
    keep_company_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    cand = db.get(DedupCandidate, candidate_id)
    if not cand or cand.status != "pending":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending merge candidate not found")

    target_id = keep_company_id if keep_company_id in {cand.company_a_id, cand.company_b_id} else cand.company_a_id
    source_id = cand.company_b_id if target_id == cand.company_a_id else cand.company_a_id

    merged = merge_companies(db, target_id=target_id, source_ids=[source_id], actor=f"user:{current_user.email}")
    cand.status = "approved"
    cand.reviewed_by = current_user.id
    cand.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "merged", "target_company_id": str(merged.id)}


@router.post("/candidates/{candidate_id}/reject")
def reject_dedup_candidate(
    candidate_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    cand = db.get(DedupCandidate, candidate_id)
    if not cand or cand.status != "pending":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending merge candidate not found")
    cand.status = "rejected"
    cand.reviewed_by = current_user.id
    cand.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "rejected"}


@router.post("/merge")
def manual_merge(
    payload: ManualMergeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    try:
        merged = merge_companies(
            db,
            target_id=payload.target_company_id,
            source_ids=payload.source_company_ids,
            actor=f"user:{current_user.email}",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"status": "merged", "target_company_id": str(merged.id)}
