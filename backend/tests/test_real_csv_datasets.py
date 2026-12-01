import os
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Company, RawImportRecord
from app.services.import_engine import CANONICAL_FIELDS

ENV_GMAPS_CSV = os.getenv("LEADFORGE_SAMPLE_GMAPS_CSV", "")
ENV_ROOFING_CSV = os.getenv("LEADFORGE_SAMPLE_RU_CSV", "")


def _first_n_lines(path: Path, n: int) -> bytes:
    lines: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as f:
        for _ in range(n):
            line = f.readline()
            if not line:
                break
            lines.append(line)
    return "".join(lines).encode("utf-8")


def _sample_gmaps_37_csv() -> bytes:
    row = {f: "" for f in CANONICAL_FIELDS}
    row.update(
        {
            "input_id": "a3cd2eee-07b0-4b74-81f6-5131d8e12458",
            "link": "https://www.google.com/maps/place/Buffalo+Roofing",
            "title": "Buffalo Roofing",
            "category": "Roofing contractor",
            "address": "5565 Transit Rd, Williamsville, NY 14221, United States",
            "website": "https://www.buffaloroofing.com/?utm_source=gmb&utm_medium=organic",
            "phone": "+1 716-444-7663",
            "review_count": "399",
            "review_rating": "4.800000",
            "cid": "15657205002494091852",
            "place_id": "ChIJ3XZAfth104kRTCIhjf6QSdk",
            "complete_address": (
                '{"street":"5565 Transit Rd","city":"Williamsville","state":"New York","postal_code":"14221","country":"US"}'
            ),
        }
    )
    header = ",".join(CANONICAL_FIELDS)
    line = ",".join(f'"{row[h].replace(chr(34), chr(34) * 2)}"' for h in CANONICAL_FIELDS)
    return f"{header}\n{line}\n".encode("utf-8")


def _sample_russian_bom_csv() -> bytes:
    content = (
        "\ufeffНазвание,Адрес,Телефон,Соцсети,Сайт,Категория,Рейтинг Google,Количество отзывов\n"
        '"Buffalo Roofing","5565 Transit Rd, Williamsville, NY 14221, United States","+1 716-444-7663",'
        '"","https://www.buffaloroofing.com/?utm_source=gmb","Roofing contractor","4.8","399"\n'
        '"Lakefront Exteriors","200 Harbor Way, Buffalo, NY 14202, United States","+1 716-555-0199",'
        '"","https://lakefrontexteriors.example/","Roofing contractor","4.7","42"\n'
    )
    return content.encode("utf-8")


def test_real_gmaps_and_russian_roofing_csv_compatibility(
    client: TestClient, auth_headers: dict[str, str], db_session: Session
):
    gmaps_path = Path(ENV_GMAPS_CSV) if ENV_GMAPS_CSV else None
    ru_path = Path(ENV_ROOFING_CSV) if ENV_ROOFING_CSV else None

    if gmaps_path and ru_path and gmaps_path.exists() and ru_path.exists():
        gmaps_name, gmaps_sample = gmaps_path.name, _first_n_lines(gmaps_path, 6)
        ru_name, ru_sample = ru_path.name, _first_n_lines(ru_path, 6)
    else:
        gmaps_name, gmaps_sample = "gmaps_37_sample.csv", _sample_gmaps_37_csv()
        ru_name, ru_sample = "russian_leads_sample.csv", _sample_russian_bom_csv()

    prev = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        files=[
            ("files", (gmaps_name, gmaps_sample, "text/csv")),
            ("files", (ru_name, ru_sample, "text/csv")),
        ],
    )
    assert prev.status_code == 200, prev.text
    preview = prev.json()
    assert preview["files"][0]["row_count"] >= 1
    assert preview["files"][1]["row_count"] >= 2
    assert preview["files"][1]["suggested_mapping"].get("Название") == "title"
    assert preview["files"][1]["suggested_mapping"].get("Телефон") == "phone"
    assert preview["files"][1]["suggested_mapping"].get("Сайт") == "website"

    commit = client.post(
        "/api/v1/imports/commit",
        headers=auth_headers,
        json={
            "staging_id": preview["staging_id"],
            "batch_name": "Multi-Schema Dataset Verification",
        },
    )
    assert commit.status_code == 201, commit.text
    batch = commit.json()
    assert batch["duplicate_records"] >= 1
    assert batch["unique_companies"] < batch["total_records"]

    buffalo = db_session.scalar(select(Company).where(Company.canonical_name.ilike("%Buffalo Roofing%")))
    assert buffalo is not None
    raw_recs = list(db_session.scalars(select(RawImportRecord).where(RawImportRecord.company_id == buffalo.id)))
    assert len(raw_recs) == 2
    gmaps_rec = next(r for r in raw_recs if r.source_filename == gmaps_name)
    assert gmaps_rec.raw_payload["cid"] == "15657205002494091852"
