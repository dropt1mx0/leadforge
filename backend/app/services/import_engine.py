import csv
import hashlib
import io
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Company,
    Contact,
    ContactSource,
    ImportBatch,
    MessagingAccount,
    RawImportRecord,
    SocialProfile,
    User,
    VerificationLog,
)
from app.services.deduplicator import (
    ensure_company_categories,
    find_dedup_match,
    record_dedup_suggestions,
)
from app.services.normalizer import normalize_mapped_record, safe_json_loads

STAGING_DIR = Path(__file__).resolve().parents[2] / "uploads" / "staging"
STAGING_DIR.mkdir(parents=True, exist_ok=True)

CANONICAL_FIELDS: list[str] = [
    "input_id",
    "link",
    "title",
    "category",
    "address",
    "open_hours",
    "popular_times",
    "website",
    "phone",
    "plus_code",
    "review_count",
    "review_rating",
    "reviews_per_rating",
    "latitude",
    "longitude",
    "cid",
    "status",
    "descriptions",
    "reviews_link",
    "thumbnail",
    "timezone",
    "price_range",
    "data_id",
    "street_view_url",
    "place_id",
    "images",
    "reservations",
    "order_online",
    "menu",
    "owner",
    "complete_address",
    "credit_cards_accepted",
    "about",
    "user_reviews",
    "user_reviews_extended",
    "emails",
    "review_collection",
]

COLUMN_ALIASES: dict[str, str] = {
    **{f: f for f in CANONICAL_FIELDS},
    "business_name": "title",
    "company": "title",
    "company_name": "title",
    "business": "title",
    "name": "title",
    "organization": "title",
    "название": "title",
    "название компании": "title",
    "компания": "title",
    "организация": "title",
    "categories": "category",
    "business_category": "category",
    "industry": "category",
    "niche": "category",
    "категория": "category",
    "рубрика": "category",
    "отрасль": "category",
    "full_address": "address",
    "street_address": "address",
    "location": "address",
    "адрес": "address",
    "полный адрес": "complete_address",
    "website_url": "website",
    "site": "website",
    "web": "website",
    "homepage": "website",
    "domain": "website",
    "url": "website",
    "сайт": "website",
    "веб-сайт": "website",
    "phone_number": "phone",
    "telephone": "phone",
    "tel": "phone",
    "mobile": "phone",
    "телефон": "phone",
    "номер телефона": "phone",
    "email": "emails",
    "email_address": "emails",
    "e-mail": "emails",
    "mail": "emails",
    "почта": "emails",
    "электронная почта": "emails",
    "google_maps": "link",
    "google maps": "link",
    "maps_url": "link",
    "source_link": "link",
    "ссылка": "link",
    "google_maps_url": "link",
    "rating": "review_rating",
    "google_rating": "review_rating",
    "рейтинг": "review_rating",
    "рейтинг google": "review_rating",
    "reviews_count": "review_count",
    "num_reviews": "review_count",
    "количество отзывов": "review_count",
    "description": "descriptions",
    "описание": "descriptions",
    "hours": "open_hours",
    "working_hours": "open_hours",
    "часы работы": "open_hours",
    "lat": "latitude",
    "lng": "longitude",
    "lon": "longitude",
    "широта": "latitude",
    "долгота": "longitude",
    "google_place_id": "place_id",
    "google_cid": "cid",
    "соцсети": "social_links",
    "social_links": "social_links",
    "socials": "social_links",
    "social": "social_links",
}


def sanitize_filename(filename: str) -> str:
    base = Path(filename or "upload.csv").name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u0400-\u04FF ]+", "_", base).strip()
    return cleaned or "upload.csv"


def _normalize_header_token(header: str) -> str:
    return re.sub(r"\s+", " ", header.lstrip("\ufeff").strip().lower())


def suggest_column_mapping(headers: list[str], sample_rows: list[dict[str, str]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used_targets: set[str] = set()

    for header in headers:
        norm_h = _normalize_header_token(header)
        underscored = norm_h.replace(" ", "_").replace("-", "_")
        target = COLUMN_ALIASES.get(norm_h) or COLUMN_ALIASES.get(underscored)
        if target and target not in used_targets:
            mapping[header] = target
            used_targets.add(target)
        else:
            # Content-based fallback when column header is unknown
            values = [str(r.get(header, "")).strip() for r in sample_rows if str(r.get(header, "")).strip()]
            inferred = _infer_column_from_values(values)
            if inferred and inferred not in used_targets:
                mapping[header] = inferred
                used_targets.add(inferred)
            else:
                mapping[header] = f"extra:{header.lstrip('\ufeff').strip()}"
    return mapping


def _infer_column_from_values(values: list[str]) -> str | None:
    if not values:
        return None
    email_hits = sum(1 for v in values if "@" in v and "." in v.split("@")[-1])
    if email_hits >= max(1, len(values) // 2):
        return "emails"
    url_hits = sum(1 for v in values if v.lower().startswith(("http://", "https://", "www.")))
    if url_hits >= max(1, len(values) // 2):
        if any("google.com/maps" in v.lower() for v in values):
            return "link"
        return "website"
    phone_hits = sum(1 for v in values if re.match(r"^\+?[\d\s\-()]{7,20}$", v))
    if phone_hits >= max(1, len(values) // 2):
        return "phone"
    return None


def _decode_csv_bytes(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def parse_tabular_bytes(filename: str, content: bytes) -> tuple[list[str], list[dict[str, str]], str]:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        text = _decode_csv_bytes(content)
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            sep = dialect.delimiter
        except csv.Error:
            sep = ","
        df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False)
        headers = [str(c).lstrip("\ufeff") for c in df.columns.tolist()]
        df.columns = headers
        rows = df.to_dict(orient="records")
        return headers, rows, "csv"

    if ext == ".xlsx":
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            ws = wb.active
            iter_rows = ws.iter_rows(values_only=True)
            first_row = next(iter_rows, None)
            if first_row is None:
                return [], [], "xlsx"
            headers = [
                str(col).lstrip("\ufeff").strip() if col is not None and str(col).strip() else f"column_{idx + 1}"
                for idx, col in enumerate(first_row)
            ]
            rows: list[dict[str, str]] = []
            for row_vals in iter_rows:
                if row_vals is None or all(v is None or str(v).strip() == "" for v in row_vals):
                    continue
                row_dict: dict[str, str] = {}
                for idx, h in enumerate(headers):
                    val = row_vals[idx] if idx < len(row_vals) else None
                    if val is None:
                        row_dict[h] = ""
                    elif isinstance(val, float) and val.is_integer():
                        row_dict[h] = str(int(val))
                    else:
                        row_dict[h] = str(val)
                rows.append(row_dict)
            return headers, rows, "xlsx"
        finally:
            wb.close()

    raise ValueError(f"Unsupported file format '{ext}'. Allowed: .csv, .xlsx")


def stage_uploaded_files(files: list[tuple[str, bytes]]) -> dict:
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    staging_id = str(uuid.uuid4())
    stage_path = STAGING_DIR / staging_id
    stage_path.mkdir(parents=True, exist_ok=True)

    file_previews: list[dict] = []
    manifest: list[dict] = []

    for orig_name, raw_bytes in files:
        if len(raw_bytes) > max_bytes:
            raise ValueError(f"File '{orig_name}' exceeds {settings.max_upload_size_mb} MB limit")
        clean_name = sanitize_filename(orig_name)
        headers, rows, fmt = parse_tabular_bytes(clean_name, raw_bytes)
        suggested = suggest_column_mapping(headers, rows[:10])

        saved_name = f"{len(manifest)}_{clean_name}"
        (stage_path / saved_name).write_bytes(raw_bytes)

        manifest.append(
            {
                "filename": clean_name,
                "stored_name": saved_name,
                "size_bytes": len(raw_bytes),
                "format": fmt,
                "row_count": len(rows),
                "headers": headers,
            }
        )
        file_previews.append(
            {
                "filename": clean_name,
                "format": fmt,
                "size_bytes": len(raw_bytes),
                "row_count": len(rows),
                "headers": headers,
                "suggested_mapping": suggested,
                "sample_rows": rows[:8],
            }
        )

    (stage_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {
        "staging_id": staging_id,
        "files": file_previews,
        "canonical_fields": CANONICAL_FIELDS + ["social_links"],
    }


def _safe_float(val: object) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _safe_int(val: object) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _parse_json_dict(val: object) -> dict | None:
    loaded = safe_json_loads(val)
    return loaded if isinstance(loaded, dict) else None


def commit_staged_import(
    db: Session,
    user: User,
    staging_id: str,
    batch_name: str,
    default_category: str | None = None,
    column_mappings: dict[str, dict[str, str]] | None = None,
) -> ImportBatch:
    # Validate staging_id is a strict UUID to prevent path traversal
    validated_id = str(uuid.UUID(staging_id))
    stage_path = STAGING_DIR / validated_id
    manifest_file = stage_path / "manifest.json"
    if not manifest_file.exists():
        raise FileNotFoundError("Staging session not found or expired")

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    override_mappings = column_mappings or {}

    batch = ImportBatch(
        user_id=user.id,
        name=batch_name.strip() or f"Import {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
        default_category=default_category.strip() if default_category else None,
        source_files=[
            {
                "filename": item["filename"],
                "size_bytes": item["size_bytes"],
                "rows": item["row_count"],
                "format": item["format"],
            }
            for item in manifest
        ],
        column_mappings=override_mappings,
        status="processing",
    )
    db.add(batch)
    db.flush()

    total_records = 0
    unique_company_ids: set[uuid.UUID] = set()
    duplicate_records = 0
    contacts_found = 0
    errors: list[dict] = []
    resolved_mappings: dict[str, dict[str, str]] = {}

    for item in manifest:
        filename = item["filename"]
        raw_bytes = (stage_path / item["stored_name"]).read_bytes()
        headers, rows, _ = parse_tabular_bytes(filename, raw_bytes)
        file_mapping = override_mappings.get(filename) or suggest_column_mapping(headers, rows[:10])
        resolved_mappings[filename] = file_mapping

        for idx, row in enumerate(rows, start=1):
            total_records += 1
            try:
                mapped_fields: dict[str, object] = {}
                extra_fields: dict[str, object] = {}
                for raw_col, raw_val in row.items():
                    target = file_mapping.get(raw_col) or f"extra:{raw_col}"
                    if target.startswith("extra:"):
                        extra_fields[target[6:]] = raw_val
                    elif target != "ignore":
                        mapped_fields[target] = raw_val

                if extra_fields:
                    mapped_fields["_extra"] = extra_fields

                norm = normalize_mapped_record(mapped_fields, default_category=batch.default_category)
                place_id = (str(mapped_fields.get("place_id") or "").strip()) or None
                cid = (str(mapped_fields.get("cid") or "").strip()) or None

                target_company, match_reasons, suggestions = find_dedup_match(
                    db, norm, place_id=place_id, cid=cid
                )

                is_duplicate = target_company is not None
                if is_duplicate and target_company is not None:
                    duplicate_records += 1
                    company = target_company
                    # Fill only missing normalized fields without overwriting existing data
                    if not company.website_url and norm.website_url:
                        company.website_url = norm.website_url
                        company.primary_domain = norm.primary_domain
                        company.website_status = norm.website_status
                        company.has_https = norm.has_https
                    if not company.primary_phone_e164 and norm.primary_phone_e164:
                        company.primary_phone_e164 = norm.primary_phone_e164
                        company.primary_phone_raw = norm.primary_phone_raw
                    if not company.primary_email and norm.primary_email:
                        company.primary_email = norm.primary_email
                    if not company.place_id and place_id:
                        company.place_id = place_id
                    if not company.cid and cid:
                        company.cid = cid
                else:
                    company = Company(
                        canonical_name=norm.canonical_name,
                        normalized_name=norm.normalized_name,
                        primary_domain=norm.primary_domain,
                        website_url=norm.website_url,
                        website_status=norm.website_status,
                        has_https=norm.has_https,
                        primary_phone_e164=norm.primary_phone_e164,
                        primary_phone_raw=norm.primary_phone_raw,
                        primary_email=norm.primary_email,
                        address_line=norm.address.address_line,
                        normalized_address=norm.address.normalized_address,
                        city=norm.address.city,
                        state=norm.address.state,
                        postal_code=norm.address.postal_code,
                        country_code=norm.address.country_code,
                        latitude=_safe_float(mapped_fields.get("latitude")),
                        longitude=_safe_float(mapped_fields.get("longitude")),
                        place_id=place_id,
                        cid=cid,
                        data_id=(str(mapped_fields.get("data_id") or "").strip()) or None,
                        plus_code=(str(mapped_fields.get("plus_code") or "").strip()) or None,
                        google_maps_url=(str(mapped_fields.get("link") or "").strip()) or None,
                        timezone=(str(mapped_fields.get("timezone") or "").strip()) or None,
                        price_range=(str(mapped_fields.get("price_range") or "").strip()) or None,
                        review_count=_safe_int(mapped_fields.get("review_count")),
                        review_rating=_safe_float(mapped_fields.get("review_rating")),
                        reviews_per_rating=_parse_json_dict(mapped_fields.get("reviews_per_rating")),
                        open_hours=_parse_json_dict(mapped_fields.get("open_hours")),
                        owner_info=_parse_json_dict(mapped_fields.get("owner")),
                        descriptions=(str(mapped_fields.get("descriptions") or "").strip()) or None,
                        overall_confidence="Medium" if (place_id or cid or norm.website_url) else "Low",
                        processing_status="imported",
                    )
                    db.add(company)
                    db.flush()

                unique_company_ids.add(company.id)
                ensure_company_categories(db, company, norm.categories)
                if suggestions:
                    record_dedup_suggestions(db, company, suggestions)

                raw_hash = hashlib.sha256(
                    json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")
                ).hexdigest()

                raw_rec = RawImportRecord(
                    batch_id=batch.id,
                    company_id=company.id,
                    source_filename=filename,
                    row_number=idx,
                    record_hash=raw_hash,
                    raw_payload=dict(row),
                    mapped_fields=mapped_fields,
                )
                db.add(raw_rec)

                # Upsert initial imported contacts with provenance
                source_url = (str(mapped_fields.get("link") or "").strip()) or None
                contacts_found += _upsert_import_contacts(
                    db, company, norm, source_filename=filename, source_url=source_url
                )

                if is_duplicate:
                    db.add(
                        VerificationLog(
                            company_id=company.id,
                            entity_type="company",
                            entity_id=company.id,
                            action="dedup_auto_merged",
                            previous_value=None,
                            new_value={"source_file": filename, "row": idx, "reasons": match_reasons},
                            actor="system:dedup",
                            notes=f"Auto-merged row {idx} from {filename} ({', '.join(match_reasons)})",
                        )
                    )
            except Exception as exc:
                errors.append({"file": filename, "row": idx, "error": str(exc)})

    batch.column_mappings = resolved_mappings
    batch.total_records = total_records
    batch.unique_companies = len(unique_company_ids)
    batch.duplicate_records = duplicate_records
    batch.contacts_found = contacts_found
    batch.errors = errors
    batch.status = "completed_with_errors" if errors else "completed"
    batch.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(batch)

    # Clean up staging directory
    for p in stage_path.glob("*"):
        p.unlink(missing_ok=True)
    stage_path.rmdir()
    return batch


def _upsert_import_contacts(
    db: Session,
    company: Company,
    norm,
    source_filename: str,
    source_url: str | None,
) -> int:
    from sqlalchemy import select

    added = 0
    for email_addr, role in norm.emails:
        existing = db.scalar(
            select(Contact).where(
                Contact.company_id == company.id,
                Contact.contact_type == "email",
                Contact.value_normalized == email_addr,
            )
        )
        if not existing:
            c = Contact(
                company_id=company.id,
                contact_type="email",
                role=role,
                value_raw=email_addr,
                value_normalized=email_addr,
                is_primary=(company.primary_email is None),
                is_from_import=True,
                status="Unverified",
                confidence="Medium",
            )
            db.add(c)
            db.flush()
            db.add(
                ContactSource(
                    company_id=company.id,
                    entity_type="contact",
                    entity_id=c.id,
                    source_type="import_csv",
                    source_url=source_url,
                    evidence_snippet=f"Imported from {source_filename}",
                )
            )
            added += 1

    for idx, p in enumerate(norm.phones):
        norm_val = p.e164 or re.sub(r"\D+", "", p.raw)
        if not norm_val:
            continue
        existing = db.scalar(
            select(Contact).where(
                Contact.company_id == company.id,
                Contact.contact_type == "phone",
                Contact.value_normalized == norm_val,
            )
        )
        if not existing:
            c = Contact(
                company_id=company.id,
                contact_type="phone",
                role="primary" if idx == 0 else "additional",
                value_raw=p.raw,
                value_normalized=norm_val,
                country_code=p.country_code,
                is_primary=(idx == 0),
                is_from_import=True,
                status="Unverified",
                confidence="Medium" if p.is_valid_format else "Low",
            )
            db.add(c)
            db.flush()
            db.add(
                ContactSource(
                    company_id=company.id,
                    entity_type="contact",
                    entity_id=c.id,
                    source_type="import_csv",
                    source_url=source_url,
                    evidence_snippet=f"Imported from {source_filename}",
                )
            )
            added += 1

    for platform, url, handle in norm.social_urls:
        existing_s = db.scalar(
            select(SocialProfile).where(
                SocialProfile.company_id == company.id,
                SocialProfile.platform == platform,
                SocialProfile.url_normalized == url,
            )
        )
        if not existing_s:
            s = SocialProfile(
                company_id=company.id,
                platform=platform,
                handle=handle,
                url=url,
                url_normalized=url,
                is_official=True,
                status="Discovered",
                confidence="Medium",
            )
            db.add(s)
            db.flush()
            db.add(
                ContactSource(
                    company_id=company.id,
                    entity_type="social_profile",
                    entity_id=s.id,
                    source_type="import_csv",
                    source_url=source_url,
                    evidence_snippet=f"Imported from {source_filename}",
                )
            )
            added += 1

    for platform, link, ident in norm.messenger_links:
        existing_m = db.scalar(
            select(MessagingAccount).where(
                MessagingAccount.company_id == company.id,
                MessagingAccount.platform == platform,
                MessagingAccount.link_normalized == link,
            )
        )
        if not existing_m:
            m = MessagingAccount(
                company_id=company.id,
                platform=platform,
                public_link=link,
                link_normalized=link,
                identifier=ident,
                status="Public Link Found",
                confidence="Medium",
            )
            db.add(m)
            db.flush()
            db.add(
                ContactSource(
                    company_id=company.id,
                    entity_type="messaging_account",
                    entity_id=m.id,
                    source_type="import_csv",
                    source_url=source_url,
                    evidence_snippet=f"Imported from {source_filename}",
                )
            )
            added += 1

    return added
