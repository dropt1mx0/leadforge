from datetime import datetime
from pydantic import BaseModel, Field


class StagedFilePreview(BaseModel):
    filename: str
    format: str
    size_bytes: int
    row_count: int
    headers: list[str]
    suggested_mapping: dict[str, str]
    sample_rows: list[dict[str, str]]


class ImportPreviewResponse(BaseModel):
    staging_id: str
    files: list[StagedFilePreview]
    canonical_fields: list[str]


class ImportCommitRequest(BaseModel):
    staging_id: str
    batch_name: str = Field(min_length=1, max_length=255)
    default_category: str | None = Field(default=None, max_length=255)
    column_mappings: dict[str, dict[str, str]] | None = None


class ImportBatchResponse(BaseModel):
    id: str
    name: str
    default_category: str | None
    source_files: list[dict]
    total_records: int
    unique_companies: int
    duplicate_records: int
    contacts_found: int
    status: str
    errors: list[dict]
    created_at: datetime
    completed_at: datetime | None
