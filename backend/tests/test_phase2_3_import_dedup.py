import io
from fastapi.testclient import TestClient
import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Company, DedupCandidate, RawImportRecord
from app.services.import_engine import CANONICAL_FIELDS
from app.services.normalizer import normalize_emails, normalize_phone, normalize_url_and_domain


def test_normalizer_functions():
    url_res = normalize_url_and_domain("https://www.buffaloroofing.com/?utm_source=gmb&utm_medium=organic")
    assert url_res.domain == "buffaloroofing.com"
    assert url_res.clean_url == "https://www.buffaloroofing.com/"
    assert not url_res.is_social

    fb_res = normalize_url_and_domain("https://www.facebook.com/BuffaloRoofingNY/?ref=page")
    assert fb_res.is_social
    assert fb_res.social_platform == "facebook"
    assert fb_res.is_shared_directory

    tg_res = normalize_url_and_domain("https://t.me/buffalo_roofing")
    assert tg_res.is_messenger
    assert tg_res.messenger_platform == "telegram"

    phones = normalize_phone("+1 716-444-7663", default_region="US")
    assert len(phones) == 1
    assert phones[0].e164 == "+17164447663"
    assert phones[0].country_code == "US"
    assert phones[0].is_valid_format

    emails = normalize_emails('["sales@buffaloroofing.com", "info@buffaloroofing.com", "bad@2x.png"]')
    assert emails == [("sales@buffaloroofing.com", "sales"), ("info@buffaloroofing.com", "general")]


def test_import_all_37_fields_extra_columns_and_xlsx(client: TestClient, auth_headers: dict[str, str], db_session: Session):
    # Build a CSV with all 37 canonical fields + 2 custom extra columns
    headers = CANONICAL_FIELDS + ["custom_crm_id", "lead_source_tag"]
    row_vals = {f: f"val_{f}" for f in CANONICAL_FIELDS}
    row_vals.update(
        {
            "input_id": "row-001",
            "link": "https://www.google.com/maps/place/Buffalo+Roofing",
            "title": "Buffalo Roofing LLC",
            "category": "Roofing contractor",
            "address": "5565 Transit Rd, Williamsville, NY 14221, United States",
            "website": "https://www.buffaloroofing.com/?utm_source=gmb",
            "phone": "+1 716-444-7663",
            "review_count": "399",
            "review_rating": "4.8",
            "latitude": "42.999559",
            "longitude": "-78.695932",
            "cid": "15657205002494091852",
            "place_id": "ChIJ3XZAfth104kRTCIhjf6QSdk",
            "complete_address": '{"street":"5565 Transit Rd","city":"Williamsville","state":"New York","postal_code":"14221","country":"US"}',
            "emails": "info@buffaloroofing.com",
            "custom_crm_id": "CRM-9981",
            "lead_source_tag": "winter-campaign",
        }
    )
    csv_line = ",".join(f'"{row_vals[h].replace(chr(34), chr(34)*2)}"' for h in headers)
    csv_bytes = (",".join(headers) + "\n" + csv_line + "\n").encode("utf-8")

    # Build a second XLSX file with Russian headers overlapping Buffalo Roofing + a phone-only collision company
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["\ufeffНазвание", "Адрес", "Телефон", "Соцсети", "Сайт", "Категория", "custom_xlsx_note"])
    ws.append([
        "Buffalo Roofing",
        "5565 Transit Rd, Williamsville, NY 14221, United States",
        "+1 716-444-7663",
        "https://instagram.com/buffaloroofing",
        "https://buffaloroofing.com/",
        "Roofing contractor",
        "from-xlsx-note",
    ])
    # Completely different company sharing the exact same phone -> MUST NOT auto-merge!
    ws.append([
        "Apex Plumbing & Heating",
        "900 Main St, Albany, NY 12207, United States",
        "+1 716-444-7663",
        "",
        "",
        "Plumber",
        "phone-collision-test",
    ])
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)
    xlsx_buf.seek(0)

    preview_res = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        files=[
            ("files", ("gmaps_37.csv", csv_bytes, "text/csv")),
            ("files", ("russian_leads.xlsx", xlsx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ],
    )
    assert preview_res.status_code == 200, preview_res.text
    preview = preview_res.json()
    assert len(preview["files"]) == 2
    assert preview["files"][0]["suggested_mapping"]["custom_crm_id"] == "extra:custom_crm_id"
    assert preview["files"][1]["suggested_mapping"].get("Название") == "title"

    commit_res = client.post(
        "/api/v1/imports/commit",
        headers=auth_headers,
        json={
            "staging_id": preview["staging_id"],
            "batch_name": "Test Multi-File Batch",
            "default_category": "Home Services",
        },
    )
    assert commit_res.status_code == 201, commit_res.text
    batch = commit_res.json()
    assert batch["total_records"] == 3
    assert batch["unique_companies"] == 2  # Buffalo Roofing merged, Apex kept separate!
    assert batch["duplicate_records"] == 1

    companies = list(db_session.scalars(select(Company).where(Company.merged_into_id.is_(None))))
    assert len(companies) == 2

    buffalo = next(c for c in companies if "Buffalo" in c.canonical_name)
    assert buffalo.cid == "15657205002494091852"
    assert buffalo.primary_domain == "buffaloroofing.com"
    assert buffalo.primary_phone_e164 == "+17164447663"

    raw_records = list(db_session.scalars(select(RawImportRecord).where(RawImportRecord.company_id == buffalo.id)))
    assert len(raw_records) == 2
    csv_raw = next(r for r in raw_records if r.source_filename == "gmaps_37.csv")
    assert csv_raw.raw_payload["custom_crm_id"] == "CRM-9981"
    assert csv_raw.raw_payload["review_collection"] == "val_review_collection"

    # Verify phone-only collision created a pending medium-confidence candidate instead of auto-merging
    cands = list(db_session.scalars(select(DedupCandidate).where(DedupCandidate.status == "pending")))
    assert len(cands) == 1
    assert cands[0].confidence == "Medium"
    assert "phone_exact_only" in cands[0].match_reasons

    # Rejecting candidate keeps both separate
    rej = client.post(f"/api/v1/dedup/candidates/{cands[0].id}/reject", headers=auth_headers)
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
