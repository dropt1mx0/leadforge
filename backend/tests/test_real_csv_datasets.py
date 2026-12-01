import os
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Company, RawImportRecord

GMAPS_CSV = Path("/home/dropt1m/gmapsdata/03356971-2e17-462b-82f9-01fa39cb22dd.csv")
ROOFING_CLEAN_CSV = Path("/home/dropt1m/Загрузки/roofing_business_leads_clean.csv")


def _first_n_lines(path: Path, n: int) -> bytes:
    lines: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for _ in range(n):
            line = f.readline()
            if not line:
                break
            lines.append(line)
    return "".join(lines).encode("utf-8")


def test_real_gmaps_and_russian_roofing_csv_compatibility(
    client: TestClient, auth_headers: dict[str, str], db_session: Session
):
    if not (GMAPS_CSV.exists() and ROOFING_CLEAN_CSV.exists()):
        return

    # Use first 6 lines (header + 5 records) from both real datasets
    gmaps_sample = _first_n_lines(GMAPS_CSV, 6)
    ru_sample = _first_n_lines(ROOFING_CLEAN_CSV, 6)

    prev = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        files=[
            ("files", (GMAPS_CSV.name, gmaps_sample, "text/csv")),
            ("files", (ROOFING_CLEAN_CSV.name, ru_sample, "text/csv")),
        ],
    )
    assert prev.status_code == 200, prev.text
    preview = prev.json()
    assert preview["files"][0]["row_count"] == 5
    assert preview["files"][1]["row_count"] == 5
    # Verify Russian BOM header mapped automatically
    assert preview["files"][1]["suggested_mapping"].get("Название") == "title"
    assert preview["files"][1]["suggested_mapping"].get("Телефон") == "phone"
    assert preview["files"][1]["suggested_mapping"].get("Сайт") == "website"

    commit = client.post(
        "/api/v1/imports/commit",
        headers=auth_headers,
        json={
            "staging_id": preview["staging_id"],
            "batch_name": "Real Dataset Verification",
        },
    )
    assert commit.status_code == 201, commit.text
    batch = commit.json()
    assert batch["total_records"] == 10
    # Both files share Buffalo Roofing (and potentially others), so unique < total
    assert batch["duplicate_records"] >= 1
    assert batch["unique_companies"] < 10

    buffalo = db_session.scalar(select(Company).where(Company.canonical_name.ilike("%Buffalo Roofing%")))
    assert buffalo is not None
    raw_recs = list(db_session.scalars(select(RawImportRecord).where(RawImportRecord.company_id == buffalo.id)))
    assert len(raw_recs) == 2
    # Confirm full 20-digit CID did NOT suffer float precision rounding
    gmaps_rec = next(r for r in raw_recs if r.source_filename == GMAPS_CSV.name)
    assert gmaps_rec.raw_payload["cid"] == "15657205002494091852"
