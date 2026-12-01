from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import (
    Category,
    Company,
    CompanyAttribute,
    CompanyCategory,
    Contact,
    ContactSource,
    MessagingAccount,
    RawImportRecord,
    SavedFilter,
    SearchResult,
    SocialProfile,
    User,
    VerificationLog,
    WebsiteScan,
)
from app.db.session import get_db
from app.services.company_queries import CompanyFilterParams, build_company_query
from app.services.enrichment import enrich_company
from app.services.intelligence import compute_lead_score
from app.services.normalizer import normalize_url_and_domain

router = APIRouter(prefix="/companies", tags=["companies"])


class CompanyPatchRequest(BaseModel):
    canonical_name: str | None = Field(default=None, min_length=1, max_length=512)
    website_url: str | None = None
    primary_phone_e164: str | None = None
    primary_email: str | None = None
    city: str | None = None
    state: str | None = None
    country_code: str | None = None
    descriptions: str | None = None
    custom_fields: dict[str, object] | None = None


class ContactCreateRequest(BaseModel):
    contact_type: str = Field(pattern="^(email|phone)$")
    value: str = Field(min_length=2, max_length=320)
    role: str = Field(default="general", max_length=32)
    status: str = Field(default="Verified", pattern="^(Verified|Discovered|Unverified|Unavailable|Rejected)$")


class ContactStatusPatchRequest(BaseModel):
    status: str = Field(pattern="^(Verified|Discovered|Unverified|Unavailable|Rejected)$")
    confidence: str | None = Field(default=None, pattern="^(High|Medium|Low)$")
    value_raw: str | None = None
    notes: str | None = None


class SocialStatusPatchRequest(BaseModel):
    status: str = Field(pattern="^(Verified|Discovered|Unverified|Unavailable|Rejected)$")
    is_official: bool | None = None


class MessengerStatusPatchRequest(BaseModel):
    status: str = Field(
        pattern="^(Public Link Found|Link Available|Not Found|Unable to Verify|Manual Verification Required)$"
    )


class SavedFilterCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    filter_payload: dict


def _serialize_company_row(db: Session, comp: Company) -> dict:
    categories = list(
        db.scalars(
            select(Category.name)
            .join(CompanyCategory, CompanyCategory.category_id == Category.id)
            .where(CompanyCategory.company_id == comp.id)
        )
    )
    contacts = list(
        db.scalars(select(Contact).where(Contact.company_id == comp.id, Contact.status != "Rejected"))
    )
    socials = list(
        db.scalars(select(SocialProfile).where(SocialProfile.company_id == comp.id, SocialProfile.status != "Rejected"))
    )
    messengers = list(db.scalars(select(MessagingAccount).where(MessagingAccount.company_id == comp.id)))
    sources_count = (
        db.scalar(select(func.count()).select_from(ContactSource).where(ContactSource.company_id == comp.id)) or 0
    )

    social_map: dict[str, list[dict]] = {}
    for s in socials:
        social_map.setdefault(s.platform, []).append(
            {"id": str(s.id), "url": s.url, "handle": s.handle, "status": s.status, "confidence": s.confidence}
        )

    msg_map: dict[str, list[dict]] = {}
    for m in messengers:
        msg_map.setdefault(m.platform, []).append(
            {"id": str(m.id), "public_link": m.public_link, "identifier": m.identifier, "status": m.status}
        )

    emails = [c for c in contacts if c.contact_type == "email"]
    phones = [c for c in contacts if c.contact_type == "phone"]

    return {
        "id": str(comp.id),
        "canonical_name": comp.canonical_name,
        "categories": categories,
        "location": ", ".join(p for p in [comp.city, comp.state, comp.country_code] if p) or comp.address_line,
        "city": comp.city,
        "country_code": comp.country_code,
        "website_url": comp.website_url,
        "primary_domain": comp.primary_domain,
        "website_status": comp.website_status,
        "has_https": comp.has_https,
        "primary_phone": comp.primary_phone_e164 or comp.primary_phone_raw or (phones[0].value_normalized if phones else None),
        "phones_count": len(phones),
        "primary_email": comp.primary_email or (emails[0].value_normalized if emails else None),
        "emails_count": len(emails),
        "socials": social_map,
        "messengers": msg_map,
        "lead_score": comp.lead_score,
        "overall_confidence": comp.overall_confidence,
        "sources_count": sources_count,
        "processing_status": comp.processing_status,
        "review_rating": comp.review_rating,
        "review_count": comp.review_count,
        "last_checked_at": comp.last_checked_at.isoformat() if comp.last_checked_at else None,
        "created_at": comp.created_at.isoformat(),
    }


@router.get("")
def list_companies(
    q: str | None = None,
    website_filter: str | None = None,
    email_filter: str | None = None,
    phone_filter: str | None = None,
    social_filter: str | None = None,
    category: str | None = None,
    country: str | None = None,
    min_rating: float | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    processing_status: str | None = None,
    batch_id: str | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    filters = CompanyFilterParams(
        q=q,
        website_filter=website_filter,
        email_filter=email_filter,
        phone_filter=phone_filter,
        social_filter=social_filter,
        category=category,
        country=country,
        min_rating=min_rating,
        min_score=min_score,
        max_score=max_score,
        processing_status=processing_status,
        batch_id=batch_id,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    stmt = build_company_query(filters)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)))
    return {
        "items": [_serialize_company_row(db, c) for c in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/meta/facets")
def list_facets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    cats = list(db.scalars(select(Category.name).order_by(Category.name)))
    countries = [
        c
        for c in db.scalars(
            select(Company.country_code)
            .where(Company.merged_into_id.is_(None), Company.country_code.is_not(None))
            .distinct()
            .order_by(Company.country_code)
        )
        if c
    ]
    return {"categories": cats, "countries": countries}


@router.get("/filters/saved")
def list_saved_filters(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    rows = db.scalars(select(SavedFilter).order_by(desc(SavedFilter.created_at)))
    return [
        {"id": str(r.id), "name": r.name, "filter_payload": r.filter_payload, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/filters/saved", status_code=status.HTTP_201_CREATED)
def create_saved_filter(
    payload: SavedFilterCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    row = SavedFilter(user_id=current_user.id, name=payload.name.strip(), filter_payload=payload.filter_payload)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": str(row.id), "name": row.name, "filter_payload": row.filter_payload}


@router.delete("/filters/saved/{filter_id}")
def delete_saved_filter(
    filter_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    row = db.get(SavedFilter, filter_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved filter not found")
    db.delete(row)
    db.commit()
    return {"status": "deleted"}


@router.get("/{company_id}")
def get_company_detail(
    company_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    comp = db.get(Company, company_id)
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    categories = list(
        db.scalars(
            select(Category.name)
            .join(CompanyCategory, CompanyCategory.category_id == Category.id)
            .where(CompanyCategory.company_id == comp.id)
        )
    )
    raw_records = [
        {
            "id": str(r.id),
            "batch_id": str(r.batch_id),
            "source_filename": r.source_filename,
            "row_number": r.row_number,
            "raw_payload": r.raw_payload,
            "created_at": r.created_at.isoformat(),
        }
        for r in db.scalars(select(RawImportRecord).where(RawImportRecord.company_id == comp.id))
    ]
    contacts = list(db.scalars(select(Contact).where(Contact.company_id == comp.id).order_by(desc(Contact.is_primary))))
    socials = list(db.scalars(select(SocialProfile).where(SocialProfile.company_id == comp.id)))
    messengers = list(db.scalars(select(MessagingAccount).where(MessagingAccount.company_id == comp.id)))
    sources = list(
        db.scalars(select(ContactSource).where(ContactSource.company_id == comp.id).order_by(desc(ContactSource.discovered_at)))
    )
    scans = list(
        db.scalars(select(WebsiteScan).where(WebsiteScan.company_id == comp.id).order_by(desc(WebsiteScan.scanned_at)))
    )
    logs = list(
        db.scalars(
            select(VerificationLog).where(VerificationLog.company_id == comp.id).order_by(desc(VerificationLog.created_at)).limit(100)
        )
    )
    searches = list(
        db.scalars(select(SearchResult).where(SearchResult.company_id == comp.id).order_by(desc(SearchResult.created_at)).limit(20))
    )
    custom_attrs = list(db.scalars(select(CompanyAttribute).where(CompanyAttribute.company_id == comp.id)))

    sources_by_entity: dict[str, list[dict]] = {}
    for src in sources:
        sources_by_entity.setdefault(str(src.entity_id), []).append(
            {
                "id": str(src.id),
                "source_type": src.source_type,
                "source_url": src.source_url,
                "evidence_snippet": src.evidence_snippet,
                "discovered_at": src.discovered_at.isoformat(),
            }
        )

    return {
        "overview": {
            "id": str(comp.id),
            "canonical_name": comp.canonical_name,
            "normalized_name": comp.normalized_name,
            "categories": categories,
            "primary_domain": comp.primary_domain,
            "website_url": comp.website_url,
            "website_status": comp.website_status,
            "has_https": comp.has_https,
            "primary_phone_e164": comp.primary_phone_e164,
            "primary_phone_raw": comp.primary_phone_raw,
            "primary_email": comp.primary_email,
            "address_line": comp.address_line,
            "city": comp.city,
            "state": comp.state,
            "postal_code": comp.postal_code,
            "country_code": comp.country_code,
            "latitude": comp.latitude,
            "longitude": comp.longitude,
            "place_id": comp.place_id,
            "cid": comp.cid,
            "plus_code": comp.plus_code,
            "google_maps_url": comp.google_maps_url,
            "timezone": comp.timezone,
            "price_range": comp.price_range,
            "descriptions": comp.descriptions,
            "overall_confidence": comp.overall_confidence,
            "processing_status": comp.processing_status,
            "merged_into_id": str(comp.merged_into_id) if comp.merged_into_id else None,
            "last_checked_at": comp.last_checked_at.isoformat() if comp.last_checked_at else None,
            "created_at": comp.created_at.isoformat(),
        },
        "raw_records": raw_records,
        "website_scans": [
            {
                "id": str(ws.id),
                "url_scanned": ws.url_scanned,
                "final_url": ws.final_url,
                "http_status": ws.http_status,
                "is_reachable": ws.is_reachable,
                "uses_https": ws.uses_https,
                "redirect_chain": ws.redirect_chain,
                "cross_domain_redirect": ws.cross_domain_redirect,
                "robots_allowed": ws.robots_allowed,
                "has_contact_page": ws.has_contact_page,
                "has_about_page": ws.has_about_page,
                "has_services_page": ws.has_services_page,
                "has_contact_form": ws.has_contact_form,
                "appears_outdated": ws.appears_outdated,
                "page_title": ws.page_title,
                "meta_description": ws.meta_description,
                "tech_hints": ws.tech_hints,
                "pages_crawled": ws.pages_crawled,
                "error_message": ws.error_message,
                "scanned_at": ws.scanned_at.isoformat(),
            }
            for ws in scans
        ],
        "phones": [
            {
                "id": str(c.id),
                "value_raw": c.value_raw,
                "value_normalized": c.value_normalized,
                "role": c.role,
                "country_code": c.country_code,
                "is_primary": c.is_primary,
                "is_from_import": c.is_from_import,
                "status": c.status,
                "confidence": c.confidence,
                "discovered_at": c.discovered_at.isoformat(),
                "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
                "sources": sources_by_entity.get(str(c.id), []),
            }
            for c in contacts
            if c.contact_type == "phone"
        ],
        "emails": [
            {
                "id": str(c.id),
                "value_raw": c.value_raw,
                "value_normalized": c.value_normalized,
                "role": c.role,
                "is_primary": c.is_primary,
                "is_from_import": c.is_from_import,
                "status": c.status,
                "confidence": c.confidence,
                "discovered_at": c.discovered_at.isoformat(),
                "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
                "sources": sources_by_entity.get(str(c.id), []),
            }
            for c in contacts
            if c.contact_type == "email"
        ],
        "socials": [
            {
                "id": str(s.id),
                "platform": s.platform,
                "handle": s.handle,
                "url": s.url,
                "is_official": s.is_official,
                "status": s.status,
                "confidence": s.confidence,
                "discovered_at": s.discovered_at.isoformat(),
                "last_checked_at": s.last_checked_at.isoformat() if s.last_checked_at else None,
                "sources": sources_by_entity.get(str(s.id), []),
            }
            for s in socials
        ],
        "messengers": [
            {
                "id": str(m.id),
                "platform": m.platform,
                "public_link": m.public_link,
                "identifier": m.identifier,
                "status": m.status,
                "confidence": m.confidence,
                "discovered_at": m.discovered_at.isoformat(),
                "last_checked_at": m.last_checked_at.isoformat() if m.last_checked_at else None,
                "sources": sources_by_entity.get(str(m.id), []),
            }
            for m in messengers
        ],
        "reviews": {
            "review_count": comp.review_count,
            "review_rating": comp.review_rating,
            "reviews_per_rating": comp.reviews_per_rating,
            "open_hours": comp.open_hours,
            "owner_info": comp.owner_info,
        },
        "intelligence": {
            "lead_score": comp.lead_score,
            "score_breakdown": comp.score_breakdown,
            "ai_summary": comp.ai_summary,
            "ai_analysis": comp.ai_analysis,
        },
        "sources": [
            {
                "id": str(src.id),
                "entity_type": src.entity_type,
                "entity_id": str(src.entity_id),
                "source_type": src.source_type,
                "source_url": src.source_url,
                "evidence_snippet": src.evidence_snippet,
                "discovered_at": src.discovered_at.isoformat(),
            }
            for src in sources
        ],
        "search_history": [
            {
                "id": str(sr.id),
                "provider": sr.provider,
                "query": sr.query,
                "purpose": sr.query_purpose,
                "selected_url": sr.selected_url,
                "results_count": len(sr.results_payload) if isinstance(sr.results_payload, list) else 0,
                "created_at": sr.created_at.isoformat(),
            }
            for sr in searches
        ],
        "verification_history": [
            {
                "id": str(log.id),
                "entity_type": log.entity_type,
                "action": log.action,
                "previous_value": log.previous_value,
                "new_value": log.new_value,
                "actor": log.actor,
                "notes": log.notes,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs
        ],
        "custom_fields": [
            {"key": a.key, "value": a.value, "source": a.source, "updated_at": a.updated_at.isoformat()}
            for a in custom_attrs
        ],
    }


@router.patch("/{company_id}")
def patch_company(
    company_id: uuid.UUID,
    payload: CompanyPatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    comp = db.get(Company, company_id)
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    changes: dict[str, dict] = {}
    for field in ("canonical_name", "primary_phone_e164", "primary_email", "city", "state", "country_code", "descriptions"):
        val = getattr(payload, field)
        if val is not None:
            prev = getattr(comp, field)
            setattr(comp, field, val.strip() if isinstance(val, str) else val)
            changes[field] = {"from": prev, "to": getattr(comp, field)}

    if payload.website_url is not None:
        norm = normalize_url_and_domain(payload.website_url)
        prev_w = comp.website_url
        comp.website_url = norm.clean_url
        comp.primary_domain = norm.domain
        comp.website_status = "unknown" if norm.clean_url else "missing"
        comp.has_https = norm.clean_url.startswith("https://") if norm.clean_url else None
        changes["website_url"] = {"from": prev_w, "to": comp.website_url}

    if payload.custom_fields:
        for k, v in payload.custom_fields.items():
            clean_k = k.strip()[:128]
            if not clean_k:
                continue
            attr = db.scalar(
                select(CompanyAttribute).where(CompanyAttribute.company_id == comp.id, CompanyAttribute.key == clean_k)
            )
            if attr:
                attr.value = v
                attr.source = f"manual:{current_user.email}"
            else:
                db.add(
                    CompanyAttribute(
                        company_id=comp.id,
                        key=clean_k,
                        value=v,
                        source=f"manual:{current_user.email}",
                        is_custom_field=True,
                    )
                )
            changes[f"custom:{clean_k}"] = {"to": v}

    if changes:
        db.add(
            VerificationLog(
                company_id=comp.id,
                entity_type="company",
                entity_id=comp.id,
                action="manual_edit",
                previous_value=None,
                new_value=changes,
                actor=f"user:{current_user.email}",
                notes="Manual company update",
            )
        )
    compute_lead_score(db, comp)
    db.commit()
    return {"status": "updated", "lead_score": comp.lead_score}


@router.post("/{company_id}/scan")
def manual_scan_company(
    company_id: uuid.UUID,
    mode: str = Query(default="manual_scan", pattern="^(deep_scan|quick_scan|refresh_scan|manual_scan)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    try:
        return enrich_company(db=db, company_id=company_id, scan_mode=mode, force_refresh=(mode == "refresh_scan"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{company_id}/contacts", status_code=status.HTTP_201_CREATED)
def add_manual_contact(
    company_id: uuid.UUID,
    payload: ContactCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    comp = db.get(Company, company_id)
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")

    norm_val = payload.value.strip().lower() if payload.contact_type == "email" else payload.value.strip()
    existing = db.scalar(
        select(Contact).where(
            Contact.company_id == comp.id,
            Contact.contact_type == payload.contact_type,
            Contact.value_normalized == norm_val,
        )
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Contact already exists for this company")

    row = Contact(
        company_id=comp.id,
        contact_type=payload.contact_type,
        role=payload.role,
        value_raw=payload.value.strip(),
        value_normalized=norm_val,
        status=payload.status,
        confidence="High" if payload.status == "Verified" else "Medium",
        last_checked_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.flush()
    db.add(
        ContactSource(
            company_id=comp.id,
            entity_type="contact",
            entity_id=row.id,
            source_type="manual",
            evidence_snippet=f"Manually added by {current_user.email}",
        )
    )
    db.add(
        VerificationLog(
            company_id=comp.id,
            entity_type="contact",
            entity_id=row.id,
            action="manual_add",
            previous_value=None,
            new_value={"value": row.value_normalized, "status": row.status},
            actor=f"user:{current_user.email}",
        )
    )
    compute_lead_score(db, comp)
    db.commit()
    return {"id": str(row.id), "status": row.status}


@router.patch("/{company_id}/contacts/{contact_id}")
def update_contact_status(
    company_id: uuid.UUID,
    contact_id: uuid.UUID,
    payload: ContactStatusPatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    row = db.get(Contact, contact_id)
    if not row or row.company_id != company_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")

    prev = {"status": row.status, "confidence": row.confidence, "value_raw": row.value_raw}
    row.status = payload.status
    if payload.confidence:
        row.confidence = payload.confidence
    elif payload.status == "Verified":
        row.confidence = "High"
    if payload.value_raw:
        row.value_raw = payload.value_raw.strip()
        row.value_normalized = payload.value_raw.strip().lower() if row.contact_type == "email" else payload.value_raw.strip()
    row.last_checked_at = datetime.now(timezone.utc)

    comp = db.get(Company, company_id)
    db.add(
        VerificationLog(
            company_id=company_id,
            entity_type="contact",
            entity_id=row.id,
            action="manual_confirm" if payload.status == "Verified" else "manual_edit",
            previous_value=prev,
            new_value={"status": row.status, "confidence": row.confidence, "value_raw": row.value_raw},
            actor=f"user:{current_user.email}",
            notes=payload.notes,
        )
    )
    if comp:
        compute_lead_score(db, comp)
    db.commit()
    return {"id": str(row.id), "status": row.status, "confidence": row.confidence}


@router.patch("/{company_id}/socials/{social_id}")
def update_social_status(
    company_id: uuid.UUID,
    social_id: uuid.UUID,
    payload: SocialStatusPatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    row = db.get(SocialProfile, social_id)
    if not row or row.company_id != company_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Social profile not found")
    prev = {"status": row.status, "is_official": row.is_official}
    row.status = payload.status
    if payload.is_official is not None:
        row.is_official = payload.is_official
    if payload.status == "Verified":
        row.confidence = "High"
    row.last_checked_at = datetime.now(timezone.utc)
    db.add(
        VerificationLog(
            company_id=company_id,
            entity_type="social_profile",
            entity_id=row.id,
            action="manual_edit",
            previous_value=prev,
            new_value={"status": row.status, "is_official": row.is_official},
            actor=f"user:{current_user.email}",
        )
    )
    db.commit()
    return {"id": str(row.id), "status": row.status}


@router.patch("/{company_id}/messengers/{messenger_id}")
def update_messenger_status(
    company_id: uuid.UUID,
    messenger_id: uuid.UUID,
    payload: MessengerStatusPatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    row = db.get(MessagingAccount, messenger_id)
    if not row or row.company_id != company_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Messenger account not found")
    prev = {"status": row.status}
    row.status = payload.status
    row.last_checked_at = datetime.now(timezone.utc)
    db.add(
        VerificationLog(
            company_id=company_id,
            entity_type="messaging_account",
            entity_id=row.id,
            action="manual_edit",
            previous_value=prev,
            new_value={"status": row.status},
            actor=f"user:{current_user.email}",
        )
    )
    db.commit()
    return {"id": str(row.id), "status": row.status}
