import uuid
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import ImportBatch, User
from app.db.session import get_db
from app.schemas.imports import (
    ImportBatchResponse,
    ImportCommitRequest,
    ImportPreviewResponse,
)
from app.services.import_engine import commit_staged_import, stage_uploaded_files

router = APIRouter(prefix="/imports", tags=["imports"])


def _to_batch_response(b: ImportBatch) -> ImportBatchResponse:
    return ImportBatchResponse(
        id=str(b.id),
        name=b.name,
        default_category=b.default_category,
        source_files=b.source_files or [],
        total_records=b.total_records,
        unique_companies=b.unique_companies,
        duplicate_records=b.duplicate_records,
        contacts_found=b.contacts_found,
        status=b.status,
        errors=b.errors or [],
        created_at=b.created_at,
        completed_at=b.completed_at,
    )


@router.post("/preview", response_model=ImportPreviewResponse)
async def preview_import(
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
) -> ImportPreviewResponse:
    if not files:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one file is required")

    loaded_files: list[tuple[str, bytes]] = []
    for f in files:
        filename = f.filename or "upload.csv"
        ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
        if ext not in {"csv", "xlsx"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported file '{filename}'. Only .csv and .xlsx are supported.",
            )
        content = await f.read()
        if not content:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"File '{filename}' is empty")
        loaded_files.append((filename, content))

    try:
        preview = stage_uploaded_files(loaded_files)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ImportPreviewResponse(**preview)


@router.post("/commit", response_model=ImportBatchResponse, status_code=status.HTTP_201_CREATED)
def commit_import(
    payload: ImportCommitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportBatchResponse:
    try:
        batch = commit_staged_import(
            db=db,
            user=current_user,
            staging_id=payload.staging_id,
            batch_name=payload.batch_name,
            default_category=payload.default_category,
            column_mappings=payload.column_mappings,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_batch_response(batch)


@router.get("/batches", response_model=list[ImportBatchResponse])
def list_batches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ImportBatchResponse]:
    batches = db.scalars(select(ImportBatch).order_by(desc(ImportBatch.created_at)).limit(100))
    return [_to_batch_response(b) for b in batches]


@router.get("/batches/{batch_id}", response_model=ImportBatchResponse)
def get_batch(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ImportBatchResponse:
    batch = db.get(ImportBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import batch not found")
    return _to_batch_response(batch)
