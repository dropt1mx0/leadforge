from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.models import (
    ApiIntegration,
    ApiUsageLog,
    AppSetting,
    ConsentRecord,
    SuppressionEntry,
    User,
)
from app.db.seed import DEFAULT_SCANNER_CONFIG, DEFAULT_SCORING_WEIGHTS
from app.db.session import get_db

router = APIRouter(prefix="/settings", tags=["settings"])


class IntegrationUpdateRequest(BaseModel):
    api_key: str | None = Field(default=None, description="Set new secret key; omit or null to keep existing")
    clear_api_key: bool = False
    is_enabled: bool | None = None
    rate_limit_rpm: int | None = Field(default=None, ge=1, le=600)
    daily_request_limit: int | None = Field(default=None, ge=1, le=100000)
    monthly_budget_usd: float | None = Field(default=None, ge=0, le=100000)
    config_json: dict | None = None


class AppSettingsUpdateRequest(BaseModel):
    scoring_weights: dict[str, int] | None = None
    scanner_config: dict | None = None
    provider_preferences: dict[str, str] | None = None


class SuppressionCreateRequest(BaseModel):
    channel: str = Field(pattern="^(email|phone|whatsapp|telegram|viber|domain)$")
    value: str = Field(min_length=2, max_length=320)
    reason: str | None = None


class ConsentCreateRequest(BaseModel):
    company_id: uuid.UUID | None = None
    channel: str = Field(pattern="^(email|whatsapp|telegram|viber)$")
    identifier: str = Field(min_length=2, max_length=320)
    consent_status: str = Field(pattern="^(opted_in|opted_out|pending)$")
    source: str = "manual"


@router.get("/integrations")
def list_integrations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    items = list(db.scalars(select(ApiIntegration).order_by(ApiIntegration.category, ApiIntegration.provider_key)))
    output: list[dict] = []
    for item in items:
        raw_secret = decrypt_secret(item.encrypted_api_key)
        today_reqs = (
            db.scalar(
                select(func.count())
                .select_from(ApiUsageLog)
                .where(
                    ApiUsageLog.provider_key == item.provider_key,
                    ApiUsageLog.cached.is_(False),
                    ApiUsageLog.created_at >= day_start,
                )
            )
            or 0
        )
        month_spend = (
            db.scalar(
                select(func.coalesce(func.sum(ApiUsageLog.estimated_cost_usd), 0)).where(
                    ApiUsageLog.provider_key == item.provider_key,
                    ApiUsageLog.created_at >= month_start,
                )
            )
            or Decimal("0")
        )
        output.append(
            {
                "provider_key": item.provider_key,
                "category": item.category,
                "display_name": item.display_name,
                "is_enabled": item.is_enabled,
                "status": item.status,
                "has_api_key": bool(raw_secret),
                "api_key_masked": mask_secret(raw_secret),
                "config_json": item.config_json or {},
                "rate_limit_rpm": item.rate_limit_rpm,
                "daily_request_limit": item.daily_request_limit,
                "monthly_budget_usd": float(item.monthly_budget_usd),
                "requests_today": int(today_reqs),
                "month_spend_usd": float(month_spend),
                "last_error": item.last_error,
                "updated_at": item.updated_at.isoformat(),
            }
        )
    return output


@router.put("/integrations/{provider_key}")
def update_integration(
    provider_key: str,
    payload: IntegrationUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    item = db.scalar(select(ApiIntegration).where(ApiIntegration.provider_key == provider_key))
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration not found")

    if payload.clear_api_key:
        item.encrypted_api_key = None
        item.is_enabled = False
        item.status = "not_configured"
        item.last_error = None
    elif payload.api_key is not None and payload.api_key.strip():
        item.encrypted_api_key = encrypt_secret(payload.api_key.strip())
        item.status = "active"
        item.last_error = None
        if payload.is_enabled is None:
            item.is_enabled = True

    if payload.is_enabled is not None:
        item.is_enabled = payload.is_enabled
        if item.is_enabled and item.encrypted_api_key and item.status in {"not_configured", "paused_auth_error"}:
            item.status = "active"
    if payload.rate_limit_rpm is not None:
        item.rate_limit_rpm = payload.rate_limit_rpm
    if payload.daily_request_limit is not None:
        item.daily_request_limit = payload.daily_request_limit
    if payload.monthly_budget_usd is not None:
        item.monthly_budget_usd = Decimal(str(payload.monthly_budget_usd))
    if payload.config_json is not None:
        item.config_json = {**(item.config_json or {}), **payload.config_json}

    db.commit()
    db.refresh(item)
    raw_secret = decrypt_secret(item.encrypted_api_key)
    return {
        "provider_key": item.provider_key,
        "status": item.status,
        "is_enabled": item.is_enabled,
        "has_api_key": bool(raw_secret),
        "api_key_masked": mask_secret(raw_secret),
    }


@router.get("/app")
def get_app_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    scoring = db.get(AppSetting, "scoring_weights")
    scanner = db.get(AppSetting, "scanner_config")
    prefs = db.get(AppSetting, "provider_preferences")
    return {
        "scoring_weights": scoring.value if scoring else DEFAULT_SCORING_WEIGHTS,
        "scanner_config": scanner.value if scanner else DEFAULT_SCANNER_CONFIG,
        "provider_preferences": prefs.value if prefs else {},
    }


@router.put("/app")
def update_app_settings(
    payload: AppSettingsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    for key, val in (
        ("scoring_weights", payload.scoring_weights),
        ("scanner_config", payload.scanner_config),
        ("provider_preferences", payload.provider_preferences),
    ):
        if val is None:
            continue
        row = db.get(AppSetting, key)
        if row:
            row.value = {**(row.value or {}), **val}
        else:
            db.add(AppSetting(key=key, value=val))
    db.commit()
    return get_app_settings(db=db, current_user=current_user)


@router.get("/usage")
def get_api_usage(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    logs = list(db.scalars(select(ApiUsageLog).order_by(desc(ApiUsageLog.created_at)).limit(100)))
    return {
        "logs": [
            {
                "id": log.id,
                "provider_key": log.provider_key,
                "operation": log.operation,
                "status_code": log.status_code,
                "success": log.success,
                "latency_ms": log.latency_ms,
                "estimated_cost_usd": float(log.estimated_cost_usd),
                "cached": log.cached,
                "error_message": log.error_message,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ]
    }


@router.get("/compliance")
def get_compliance_lists(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    suppression = list(db.scalars(select(SuppressionEntry).order_by(desc(SuppressionEntry.created_at)).limit(200)))
    consents = list(db.scalars(select(ConsentRecord).order_by(desc(ConsentRecord.recorded_at)).limit(200)))
    return {
        "suppression_list": [
            {
                "id": str(s.id),
                "channel": s.channel,
                "value_normalized": s.value_normalized,
                "reason": s.reason,
                "created_at": s.created_at.isoformat(),
            }
            for s in suppression
        ],
        "consent_records": [
            {
                "id": str(c.id),
                "company_id": str(c.company_id) if c.company_id else None,
                "channel": c.channel,
                "identifier": c.identifier,
                "consent_status": c.consent_status,
                "source": c.source,
                "recorded_at": c.recorded_at.isoformat(),
            }
            for c in consents
        ],
    }


@router.post("/suppression", status_code=status.HTTP_201_CREATED)
def add_suppression_entry(
    payload: SuppressionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    norm = payload.value.strip().lower()
    existing = db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.channel == payload.channel,
            SuppressionEntry.value_normalized == norm,
        )
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Entry already in suppression list")
    row = SuppressionEntry(channel=payload.channel, value_normalized=norm, reason=payload.reason)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "channel": row.channel, "value_normalized": row.value_normalized}


@router.delete("/suppression/{entry_id}")
def delete_suppression_entry(
    entry_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    row = db.get(SuppressionEntry, entry_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suppression entry not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.post("/consent", status_code=status.HTTP_201_CREATED)
def record_consent(
    payload: ConsentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    norm_id = payload.identifier.strip().lower()
    row = ConsentRecord(
        company_id=payload.company_id,
        channel=payload.channel,
        identifier=norm_id,
        consent_status=payload.consent_status,
        source=payload.source,
    )
    db.add(row)
    if payload.consent_status == "opted_out":
        exists_sup = db.scalar(
            select(SuppressionEntry).where(
                SuppressionEntry.channel == payload.channel,
                SuppressionEntry.value_normalized == norm_id,
            )
        )
        if not exists_sup:
            db.add(
                SuppressionEntry(
                    channel=payload.channel,
                    value_normalized=norm_id,
                    reason=f"Opt-out recorded via {payload.source}",
                )
            )
    db.commit()
    return {"id": str(row.id), "consent_status": row.consent_status}
