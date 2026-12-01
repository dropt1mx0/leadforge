import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import ExportPreset, User
from app.db.session import get_db
from app.services.company_queries import CompanyFilterParams
from app.services.exporter import build_export_rows, render_export_bytes

router = APIRouter(prefix="/exports", tags=["exports"])


class ExportRequest(BaseModel):
    format: str = Field(default="csv", pattern="^(csv|xlsx|json)$")
    include_normalized: bool = True
    include_original: bool = False
    include_provenance: bool = True
    q: str | None = None
    website_filter: str | None = None
    email_filter: str | None = None
    phone_filter: str | None = None
    social_filter: str | None = None
    category: str | None = None
    country: str | None = None
    min_rating: float | None = None
    min_score: int | None = None
    max_score: int | None = None
    processing_status: str | None = None
    batch_id: str | None = None


class ExportPresetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    format: str = Field(default="csv", pattern="^(csv|xlsx|json)$")
    options: dict


@router.post("/download")
def download_export(
    payload: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    filters = CompanyFilterParams(
        q=payload.q,
        website_filter=payload.website_filter,
        email_filter=payload.email_filter,
        phone_filter=payload.phone_filter,
        social_filter=payload.social_filter,
        category=payload.category,
        country=payload.country,
        min_rating=payload.min_rating,
        min_score=payload.min_score,
        max_score=payload.max_score,
        processing_status=payload.processing_status,
        batch_id=payload.batch_id,
    )
    headers, rows = build_export_rows(
        db=db,
        filters=filters,
        include_normalized=payload.include_normalized,
        include_original=payload.include_original,
        include_provenance=payload.include_provenance,
    )
    content, media_type, filename = render_export_bytes(payload.format, headers, rows)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/presets")
def list_export_presets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    rows = db.scalars(select(ExportPreset).order_by(desc(ExportPreset.created_at)))
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "format": r.format,
            "options": r.options,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/presets", status_code=status.HTTP_201_CREATED)
def create_export_preset(
    payload: ExportPresetCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    row = ExportPreset(
        user_id=current_user.id,
        name=payload.name.strip(),
        format=payload.format,
        options=payload.options,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "name": row.name, "format": row.format, "options": row.options}


@router.delete("/presets/{preset_id}")
def delete_export_preset(
    preset_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    row = db.get(ExportPreset, preset_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export preset not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}
