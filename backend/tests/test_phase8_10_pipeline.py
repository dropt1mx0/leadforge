import io
import json
from fastapi.testclient import TestClient
import httpx
import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import encrypt_secret
from app.db.models import ApiIntegration, Company, RawImportRecord, SearchJob, SearchJobItem
from app.services.ai.providers import AIAnalysisOutput, _parse_ai_json
from app.services.intelligence import analyze_company_intelligence, compute_lead_score
from app.workers.tasks import process_enrichment_job


def test_lead_score_and_hallucination_guard(db_session: Session):
    c_no_site = Company(
        canonical_name="NoSite Plumbing",
        normalized_name="nosite plumbing",
        primary_phone_e164="+17165550101",
        website_status="missing",
        review_count=25,
    )
    db_session.add(c_no_site)
    db_session.commit()

    breakdown = compute_lead_score(db_session, c_no_site)
    # no_website(+30) + public_phone(+5) + active_business_signals(+10) = 45
    assert breakdown["total_score"] == 45
    assert "financial standing" in breakdown["disclaimer"]

    intel = analyze_company_intelligence(db_session, c_no_site, use_ai=False)
    assert intel["analysis"]["provider"] == "deterministic_fallback"
    assert intel["analysis"]["ai_configured"] is False

    # Test AI JSON hallucination stripper blocks fabricated email/URL
    context = {"known_urls": ["https://buffaloroofing.com/"], "known_emails": ["info@buffaloroofing.com"]}
    parsed = _parse_ai_json(
        json.dumps(
            {
                "business_focus": "Roofing",
                "summary": "Reach out to fake@madeup.org or visit https://evil-hallucinated.com/page and https://buffaloroofing.com/.",
                "website_needs": ["Add contact form"],
                "recommendations": ["Use info@buffaloroofing.com"],
                "score_explanation": "No contact form.",
            }
        ),
        "openai_ai",
        context,
    )
    assert isinstance(parsed, AIAnalysisOutput)
    assert "[redacted-unverified-email]" in parsed.summary
    assert "[redacted-unverified-url]" in parsed.summary
    assert "https://buffaloroofing.com/" in parsed.summary
    assert "info@buffaloroofing.com" in parsed.recommendations[0]


def test_api_end_to_end_leads_export_settings_and_webhooks(client: TestClient, auth_headers: dict[str, str], db_session: Session):
    # 1. Import a sample CSV
    csv_data = (
        "title,category,address,website,phone,emails,custom_col\n"
        "\"Empire Roofing\",\"Roofing contractor\",\"100 Main St, Buffalo, NY, US\",\"\",\"+1 716-555-1212\",\"sales@empireroof.example\",\"TAG-A\"\n"
    ).encode("utf-8")

    prev = client.post(
        "/api/v1/imports/preview",
        headers=auth_headers,
        files=[("files", ("leads.csv", csv_data, "text/csv"))],
    )
    assert prev.status_code == 200
    commit = client.post(
        "/api/v1/imports/commit",
        headers=auth_headers,
        json={"staging_id": prev.json()["staging_id"], "batch_name": "E2E Batch"},
    )
    assert commit.status_code == 201

    # 2. List companies & filter without website
    leads_res = client.get("/api/v1/companies?website_filter=missing", headers=auth_headers)
    assert leads_res.status_code == 200
    assert leads_res.json()["total"] == 1
    comp_id = leads_res.json()["items"][0]["id"]

    # 3. Company detail + manual scan (graceful unconfigured search warning)
    scan_res = client.post(f"/api/v1/companies/{comp_id}/scan?mode=deep_scan", headers=auth_headers)
    assert scan_res.status_code == 200
    assert scan_res.json()["status"] == "enriched"
    assert "No active search provider configured" in scan_res.json()["warnings"][0]

    detail_res = client.get(f"/api/v1/companies/{comp_id}", headers=auth_headers)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["raw_records"][0]["raw_payload"]["custom_col"] == "TAG-A"
    assert detail["intelligence"]["lead_score"] > 0

    # 4. Manual contact confirmation + edit
    email_id = detail["emails"][0]["id"]
    patch_contact = client.patch(
        f"/api/v1/companies/{comp_id}/contacts/{email_id}",
        headers=auth_headers,
        json={"status": "Verified", "notes": "Confirmed via phone"},
    )
    assert patch_contact.status_code == 200
    assert patch_contact.json()["status"] == "Verified"

    # 5. Export CSV & XLSX including original fields & provenance
    exp_csv = client.post(
        "/api/v1/exports/download",
        headers=auth_headers,
        json={"format": "csv", "include_normalized": True, "include_original": True, "include_provenance": True},
    )
    assert exp_csv.status_code == 200
    csv_text = exp_csv.content.decode("utf-8-sig")
    assert "Empire Roofing" in csv_text
    assert "orig:custom_col" in csv_text
    assert "TAG-A" in csv_text
    assert "Lead Score" in csv_text
    assert "Verification Status" in csv_text

    exp_xlsx = client.post(
        "/api/v1/exports/download",
        headers=auth_headers,
        json={"format": "xlsx", "include_normalized": True, "include_original": False, "include_provenance": True},
    )
    assert exp_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(exp_xlsx.content))
    assert wb.active.max_row == 2

    # 6. Settings API key masking (never leak plaintext)
    upd = client.put(
        "/api/v1/settings/integrations/brave_search",
        headers=auth_headers,
        json={"api_key": "BSA_SECRET_KEY_VALUE_9999", "is_enabled": True},
    )
    assert upd.status_code == 200
    assert upd.json()["api_key_masked"] == "BSA_••••9999"
    assert "BSA_SECRET_KEY_VALUE_9999" not in upd.text

    integ_list = client.get("/api/v1/settings/integrations", headers=auth_headers)
    assert integ_list.status_code == 200
    assert "BSA_SECRET_KEY_VALUE_9999" not in integ_list.text

    # 7. Dashboard summary KPIs
    dash = client.get("/api/v1/dashboard/summary", headers=auth_headers)
    assert dash.status_code == 200
    assert dash.json()["kpis"]["unique_companies"] == 1
    assert dash.json()["kpis"]["processed_companies"] == 1

    # 8. WhatsApp opt-out webhook adds suppression entry
    wa_hook = client.post(
        "/api/v1/webhooks/whatsapp",
        json={"entry": [{"changes": [{"value": {"messages": [{"from": "+17165551212", "text": {"body": "STOP"}}]}}]}]},
    )
    assert wa_hook.status_code == 200
    comp_lists = client.get("/api/v1/settings/compliance", headers=auth_headers)
    assert any(s["value_normalized"] == "+17165551212" for s in comp_lists.json()["suppression_list"])


def test_worker_job_pause_resume_and_partial_saves(db_session: Session):
    c1 = Company(canonical_name="Alpha Co", normalized_name="alpha", website_status="missing")
    c2 = Company(canonical_name="Beta Co", normalized_name="beta", website_status="missing")
    db_session.add_all([c1, c2])
    db_session.flush()

    # Pre-paused job should halt cleanly without running items
    paused_job = SearchJob(job_type="deep_scan", status="paused", total_items=2)
    db_session.add(paused_job)
    db_session.flush()
    db_session.add_all(
        [SearchJobItem(job_id=paused_job.id, company_id=c1.id), SearchJobItem(job_id=paused_job.id, company_id=c2.id)]
    )
    db_session.commit()

    bind_engine = db_session.get_bind()
    factory = sessionmaker(bind=bind_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    halted = process_enrichment_job(str(paused_job.id), session_factory=factory)
    assert halted["status"] == "paused"

    # Resume by setting status='queued'
    paused_job.status = "queued"
    db_session.commit()

    res = process_enrichment_job(str(paused_job.id), session_factory=factory)
    assert res["status"] == "completed"
    assert res["processed"] == 2
    assert res["succeeded"] == 2

    db_session.expire_all()
    refreshed_job = db_session.get(SearchJob, paused_job.id)
    assert refreshed_job.status == "completed"
    assert refreshed_job.succeeded_items == 2
