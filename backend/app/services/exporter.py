import csv
import io
import json
import re

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Category,
    CompanyCategory,
    Contact,
    ContactSource,
    MessagingAccount,
    RawImportRecord,
    SocialProfile,
)
from app.services.company_queries import CompanyFilterParams, build_company_query


def _safe_spreadsheet_cell(value: object) -> str:
    if value is None:
        return ""
    s = str(value)
    # Prevent CSV/Excel formula injection while leaving normal +E.164 phone numbers intact
    if s.startswith(("=", "@", "\t", "\r")) or re.match(r"^[+-][A-Za-z(]", s):
        return f"'{s}"
    return s


def build_export_rows(
    db: Session,
    filters: CompanyFilterParams,
    include_normalized: bool = True,
    include_original: bool = False,
    include_provenance: bool = True,
    limit: int = 10000,
) -> tuple[list[str], list[dict[str, object]]]:
    stmt = build_company_query(filters).limit(limit)
    companies = list(db.scalars(stmt))

    rows: list[dict[str, object]] = []
    original_keys: list[str] = []
    seen_orig_keys: set[str] = set()

    for comp in companies:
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
        sources = list(db.scalars(select(ContactSource).where(ContactSource.company_id == comp.id)))

        row: dict[str, object] = {}

        if include_normalized:
            emails = [c.value_normalized for c in contacts if c.contact_type == "email"]
            phones = [c.value_normalized for c in contacts if c.contact_type == "phone"]
            social_map: dict[str, list[str]] = {}
            for s in socials:
                social_map.setdefault(s.platform, []).append(s.url)
            msg_map: dict[str, list[str]] = {}
            for m in messengers:
                msg_map.setdefault(m.platform, []).append(m.public_link)

            row.update(
                {
                    "Company ID": str(comp.id),
                    "Business": comp.canonical_name,
                    "Category": ", ".join(categories),
                    "Location": ", ".join(p for p in [comp.city, comp.state, comp.country_code] if p)
                    or (comp.address_line or ""),
                    "Website": comp.website_url or "",
                    "Website Status": comp.website_status,
                    "Phone": comp.primary_phone_e164 or (phones[0] if phones else (comp.primary_phone_raw or "")),
                    "All Phones": "; ".join(phones),
                    "Email": comp.primary_email or (emails[0] if emails else ""),
                    "All Emails": "; ".join(emails),
                    "Instagram": "; ".join(social_map.get("instagram", [])),
                    "Facebook": "; ".join(social_map.get("facebook", [])),
                    "LinkedIn": "; ".join(social_map.get("linkedin", [])),
                    "TikTok": "; ".join(social_map.get("tiktok", [])),
                    "YouTube": "; ".join(social_map.get("youtube", [])),
                    "Pinterest": "; ".join(social_map.get("pinterest", [])),
                    "X": "; ".join(social_map.get("x", [])),
                    "Telegram": "; ".join(msg_map.get("telegram", [])),
                    "WhatsApp": "; ".join(msg_map.get("whatsapp", [])),
                    "Viber": "; ".join(msg_map.get("viber", [])),
                }
            )

        if include_provenance:
            source_labels = []
            for src in sources:
                lbl = src.source_url or src.source_type
                if lbl not in source_labels:
                    source_labels.append(lbl)
            statuses = []
            for c in contacts:
                statuses.append(f"{c.contact_type}:{c.value_normalized}={c.status}")
            row.update(
                {
                    "Contact Source": "; ".join(source_labels[:8]),
                    "Verification Status": "; ".join(statuses[:8]) or comp.processing_status,
                    "Confidence": comp.overall_confidence,
                    "Last Checked": comp.last_checked_at.isoformat() if comp.last_checked_at else "",
                    "Lead Score": comp.lead_score,
                }
            )

        if include_original:
            raw_rec = db.scalar(
                select(RawImportRecord).where(RawImportRecord.company_id == comp.id).limit(1)
            )
            if raw_rec and isinstance(raw_rec.raw_payload, dict):
                for orig_k, orig_v in raw_rec.raw_payload.items():
                    col_name = f"orig:{orig_k}"
                    if col_name not in seen_orig_keys:
                        seen_orig_keys.add(col_name)
                        original_keys.append(col_name)
                    row[col_name] = orig_v

        rows.append(row)

    base_headers: list[str] = []
    if include_normalized:
        base_headers.extend(
            [
                "Company ID",
                "Business",
                "Category",
                "Location",
                "Website",
                "Website Status",
                "Phone",
                "All Phones",
                "Email",
                "All Emails",
                "Instagram",
                "Facebook",
                "LinkedIn",
                "TikTok",
                "YouTube",
                "Pinterest",
                "X",
                "Telegram",
                "WhatsApp",
                "Viber",
            ]
        )
    if include_provenance:
        base_headers.extend(["Contact Source", "Verification Status", "Confidence", "Last Checked", "Lead Score"])
    base_headers.extend(original_keys)

    return base_headers, rows


def render_export_bytes(fmt: str, headers: list[str], rows: list[dict[str, object]]) -> tuple[bytes, str, str]:
    fmt_lower = fmt.lower()
    if fmt_lower == "json":
        payload = json.dumps(rows, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        return payload, "application/json", "leadforge_export.json"

    if fmt_lower == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({h: _safe_spreadsheet_cell(r.get(h, "")) for h in headers})
        return buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", "leadforge_export.csv"

    if fmt_lower == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "LeadForge Export"
        ws.append(headers)
        for r in rows:
            ws.append([_safe_spreadsheet_cell(r.get(h, "")) for h in headers])
        out = io.BytesIO()
        wb.save(out)
        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "leadforge_export.xlsx",
        )

    raise ValueError(f"Unsupported export format '{fmt}'. Expected csv, xlsx, or json.")
