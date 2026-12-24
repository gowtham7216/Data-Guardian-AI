import asyncio
import json

import pandas as pd

import backend_server
from app.data_profiler import profile_dataframe
from app.data_quality_agent import DataQualityAgent
from app.deduplicator import find_duplicates
from app.schema_canonicalizer import canonicalize_confirmed_mapping
from app.schema_mapping import suggested_mapping
from app.validator import validate_universal_rows


def test_level1_datablist_organization_headers_auto_canonicalize_on_analyze():
    csv_bytes = (
        b"Organization Id,Name,Website,Country,Industry,Number of employees\n"
        b"org-1,Acme Inc,https://acme.com,USA,Software,120\n"
        b"org-2,Acme Incorporated,https://acme.com,United States,tech,120\n"
        b"org-3,???,bad url,US,Healthcare,50\n"
    )

    class Upload:
        filename = "organizations.csv"

        async def read(self):
            return csv_bytes

    async def run():
        response = await backend_server.analyze(Upload())
        mapping = response["schema_mapping"]
        assert mapping["company"]["source_column"] == "name"
        assert mapping["website"]["source_column"] == "website"
        assert mapping["country"]["source_column"] == "country"
        assert mapping["industry"]["source_column"] == "industry"
        assert any(issue["field"] == "company" and issue["status"] == "invalid" for issue in response["issues"])
        assert any(issue["field"] == "website" and issue["status"] == "invalid" for issue in response["issues"])
        assert len(response["duplicates"]) >= 1

    asyncio.run(run())


def test_level1_bare_domain_content_detection_and_industry_canonicalization():
    df = pd.DataFrame({
        "org_name": ["Acme"],
        "web_host": ["acme.com"],
        "sector": ["saas"],
    })
    profile = profile_dataframe(df)
    assert profile["schema"]["company"]["source_column"] == "org_name"
    assert profile["schema"]["domain"]["source_column"] == "web_host"
    assert profile["schema"]["industry"]["source_column"] == "sector"

    canonical = canonicalize_confirmed_mapping(
        df,
        {
            "company": {"source_column": "org_name", "status": "confirmed"},
            "industry": {"source_column": "sector", "status": "confirmed"},
        },
    )
    assert canonical["company"].tolist() == ["Acme"]
    assert canonical["industry"].tolist() == ["saas"]


def test_level2_deduplicator_works_with_non_canonical_b2b_columns():
    df = pd.DataFrame({
        "vendor_name": ["Tata Steel Limited", "Tata Steel Ltd", "Zoho Corp"],
        "work_email": ["sales@tatasteel.com", "sales@tatasteel.com", "info@zoho.com"],
        "phone_1": ["+91-9876543210", "919876543210", "1112223333"],
        "hq_country": ["India", "India", "India"],
    })
    dups = find_duplicates(df)
    assert len(dups) >= 1
    assert dups[0]["row_1"] == 0 and dups[0]["row_2"] == 1


def test_level2_suggestions_and_export_map_back_to_original_columns():
    async def run():
        csv_bytes = (
            b"organization_name,work_email,sector\n"
            b"Acme Corp,JOHN@ACME.COM,tech\n"
        )

        class Upload:
            filename = "crm.csv"

            async def read(self):
                return csv_bytes

        analysis = await backend_server.analyze(Upload())
        suggestions = analysis["suggestions"]
        assert len(suggestions) == 1
        row_sugg = suggestions[0]["suggestions"]
        assert row_sugg["email"]["corrected"] == "john@acme.com"
        assert row_sugg["email"]["source_column"] == "work_email"
        assert row_sugg["industry"]["standardized"] == "Technology"
        assert row_sugg["industry"]["source_column"] == "sector"

        resp = await backend_server.export_data(
            backend_server.ExportRequest(accepted_suggestions=suggestions, format="json")
        )
        exported = json.loads(resp.body.decode("utf-8"))
        assert exported[0]["work_email"] == "john@acme.com"
        assert exported[0]["sector"] == "Technology"
        assert "email" not in exported[0]

    asyncio.run(run())


def test_level2_apply_corrections_ignores_summary_placeholders():
    df = pd.DataFrame({
        "task_id": [1, 2],
        "notes": ["ok", None],
    })
    agent = DataQualityAgent(df)
    result = agent.analyze()
    cleaned = agent.apply_corrections(result["suggestions"])
    assert cleaned.loc[0, "notes"] == "ok"


def test_level3_universal_consistency_detects_casing_and_date_drift():
    inconsistent_df = pd.DataFrame({
        "task_id": [1, 2, 3, 4],
        "status": ["Pending", "pending", "PENDING", "Shipped"],
        "due_date": ["2026-01-01", "01/02/2026", "2026-01-03", "2026-01-04"],
    })
    res = DataQualityAgent(inconsistent_df).analyze()
    assert res["consistency_score"] < 1.0
    assert res["metrics"]["consistency_violations"] > 0

    consistent_df = pd.DataFrame({
        "task_id": [1, 2, 3],
        "status": ["Pending", "Shipped", "Pending"],
        "due_date": ["2026-01-01", "2026-01-02", "2026-01-03"],
    })
    clean_res = DataQualityAgent(consistent_df).analyze()
    assert clean_res["consistency_score"] == 1.0
    assert clean_res["metrics"]["consistency_violations"] == 0


def test_level3_universal_large_dataset_uncapped_metrics_and_non_starved_checks():
    data = {f"col_{i}": [None if r < 60 else f"val_{r}" for r in range(120)] for i in range(10)}
    data["row_id"] = list(range(120))
    data["amount"] = ["bad_num" if r < 10 else r for r in range(120)]
    df = pd.DataFrame(data)
    df = pd.concat([df, df.iloc[[119]]], ignore_index=True)

    issues = validate_universal_rows(df)
    assert any(i["field"] == "amount" and i["status"] == "invalid" for i in issues)
    assert any(i["field"] == "row" and i["status"] == "invalid" for i in issues)

    res = DataQualityAgent(df).analyze()
    assert res["metrics"]["missing_fields"] == 600
    assert res["metrics"]["invalid_fields"] == 11
    assert res["metrics"]["affected_rows"] == 61
    assert res["metrics"]["clean_rows"] == 60


def test_date_and_id_columns_are_never_mapped_to_phone():
    df = pd.DataFrame({
        "employee_id": ["1000001", "1000002", "1000003"],
        "last_contact_date": ["2024-04-06", "2024-05-11", "06/15/2024"],
        "next_followup_date": ["2024/07/01", "2024-08-19", "2024-09-30"],
    })
    profile = profile_dataframe(df)
    assert profile["schema"]["phone"] is None
    assert suggested_mapping(profile)["phone"]["source_column"] is None


def test_large_dataset_profiler_dedup_and_llm_budget_stay_bounded(monkeypatch):
    import app.data_quality_agent as agent_mod

    n = 3000
    df = pd.DataFrame({
        "company": [f"Acme*Org_{i}" for i in range(n)],
        "email": [f"user{i}@acme{i}.com" for i in range(n)],
        "website": [f"https://acme{i}.com" for i in range(n)],
    })

    calls = 0
    fake_clock = [0.0]

    def advancing_llm(_prompt):
        nonlocal calls
        calls += 1
        fake_clock[0] += 7.0
        return '{"normalized": "Acme Org", "confidence": 0.9}'

    monkeypatch.setattr(agent_mod, "call_llama", advancing_llm)
    monkeypatch.setattr(agent_mod.time, "perf_counter", lambda: fake_clock[0])

    agent = DataQualityAgent(df)
    res = agent.analyze()
    assert res["profile"]["row_count"] == n
    assert calls <= 2


def test_dedup_oversized_block_scales_linearly():
    n = 2000
    df = pd.DataFrame({
        "company": ["Acme Global Corp" for _ in range(n)],
        "domain": ["acmeglobal.com" for _ in range(n)],
    })
    dups = find_duplicates(df)
    assert len(dups) == n - 1


def test_hybrid_dataset_with_clean_b2b_and_messy_extra_columns_does_not_score_100():
    df = pd.DataFrame([
        {"job_title": "Engineer", "last_contact_date": "2024-01-01", "active_flag": "Yes", "response_rate": "20%"},
        {"job_title": "Manager", "last_contact_date": "unknown", "active_flag": "No", "response_rate": 15},
        {"job_title": "Director", "last_contact_date": "not a date", "active_flag": "maybe", "response_rate": 25},
        {"job_title": "Analyst", "last_contact_date": "01/05/2024", "active_flag": "Yes", "response_rate": 30},
        {"job_title": "Analyst", "last_contact_date": "01/05/2024", "active_flag": "Yes", "response_rate": 30},
        {"job_title": "VP Sales", "last_contact_date": "2024-02-01", "active_flag": "No", "response_rate": 40},
    ])
    res = backend_server.process_dataframe_analysis(df)
    assert res["quality_score"] < 100.0
    assert res["completeness_score"] < 1.0
    assert res["validity_score"] < 1.0
    assert res["uniqueness_score"] < 1.0
    assert res["consistency_score"] < 1.0
    assert len(res["issues"]) >= 3


def test_analyze_rejects_oversized_upload_with_413(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(backend_server, "MAX_UPLOAD_SIZE_BYTES", 1024)
    client = TestClient(backend_server.app)
    payload = b"company,email\n" + (b"Acme,test@acme.com\n" * 100)
    resp = client.post("/analyze", files={"file": ("too_big.csv", payload, "text/csv")})
    assert resp.status_code == 413
    assert "500 MB" in resp.json().get("error", "")


def test_export_uses_dataset_name_for_csv_json_and_generates_pdf():
    from fastapi.testclient import TestClient

    client = TestClient(backend_server.app)
    csv_bytes = (
        "company,email,country,notes\n"
        "Acme Corp,JOHN@ACME.COM,usa,Cafe — résumé 🚀\n"
        "Beta Inc,bad-email,UK,Standard\n"
    ).encode("utf-8")

    analyze_resp = client.post("/analyze", files={"file": ("customer leads.csv", csv_bytes, "text/csv")})
    assert analyze_resp.status_code == 200
    payload = analyze_resp.json()

    csv_resp = client.post("/export", json={"format": "csv", "accepted_suggestions": payload["suggestions"]})
    assert csv_resp.status_code == 200
    assert 'filename="customer_leads_cleaned_data.csv"' in csv_resp.headers.get("content-disposition", "")

    json_resp = client.post("/export", json={"format": "json"})
    assert json_resp.status_code == 200
    assert 'filename="customer_leads_cleaned_data.json"' in json_resp.headers.get("content-disposition", "")

    pdf_resp = client.post("/export", json={"format": "pdf", "accepted_suggestions": payload["suggestions"]})
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers.get("content-type", "").startswith("application/pdf")
    assert 'filename="customer_leads_cleaned_report.pdf"' in pdf_resp.headers.get("content-disposition", "")
    assert pdf_resp.content.startswith(b"%PDF-")
    assert len(pdf_resp.content) > 1000


def test_partial_schema_confirm_and_clear_preserve_other_rows():
    from fastapi.testclient import TestClient

    client = TestClient(backend_server.app)
    csv_bytes = (
        b"organization_name,contact_email,mobile_number\n"
        b"Acme Corp,a@acme.com,5551234567\n"
    )
    resp = client.post("/analyze", files={"file": ("crm.csv", csv_bytes, "text/csv")})
    assert resp.status_code == 200

    confirm_company = client.post(
        "/schema/confirm",
        json={"mapping": {"company": "organization_name"}, "partial": True},
    )
    assert confirm_company.status_code == 200
    m1 = confirm_company.json()["confirmed_mapping"]
    assert m1["company"]["status"] == "confirmed"
    assert m1["email"]["status"] == "suggested"
    assert m1["phone"]["status"] == "suggested"

    clear_phone = client.post(
        "/schema/confirm",
        json={"mapping": {"phone": None}, "partial": True},
    )
    assert clear_phone.status_code == 200
    m2 = clear_phone.json()["confirmed_mapping"]
    assert m2["company"]["status"] == "confirmed"
    assert m2["phone"]["status"] == "rejected"
    assert m2["phone"]["source_column"] is None
    assert m2["email"]["status"] == "suggested"


def test_validation_upgrade_semantic_pattern_chronology_and_universal_autofix():
    rows = []
    for i in range(40):
        rows.append({
            "record_code": f"REC-{10000 + i}",
            "tenure_years": 2 + (i % 5),
            "response_rate_pct": 10 + (i % 60),
            "start_date": "2024-03-01",
            "end_date": "2024-06-01",
            "account_tier": "Enterprise" if i % 2 == 0 else "Growth",
            "budget": "15000",
        })
    # Inject semantic, pattern, chronology, typo & numeric symbol anomalies
    rows[0]["record_code"] = "BAD"
    rows[1]["tenure_years"] = -3
    rows[2]["response_rate_pct"] = 145
    rows[3]["end_date"] = "2024-01-15"  # before start_date
    rows[4]["account_tier"] = "Enterprse"  # typo
    rows[5]["budget"] = "$25,000"  # dirty numeric symbol

    df = pd.DataFrame(rows)
    res = backend_server.process_dataframe_analysis(df)

    fields_flagged = {(i["field"], i["status"]) for i in res["issues"]}
    assert ("record_code", "invalid") in fields_flagged
    assert ("tenure_years", "invalid") in fields_flagged
    assert ("response_rate_pct", "invalid") in fields_flagged
    assert ("end_date", "invalid") in fields_flagged
    assert ("account_tier", "invalid") in fields_flagged
    assert ("budget", "invalid") in fields_flagged
    assert res["quality_score"] < 100.0

    # Universal auto-fix suggestions fix both "$25,000" -> "25000" and "Enterprse" -> "Enterprise"
    suggs_by_row = {item["row"]: item["suggestions"] for item in res["suggestions"]}
    assert suggs_by_row[4]["account_tier"]["corrected"] == "Enterprise"
    assert suggs_by_row[5]["budget"]["corrected"] == "25000"


def test_custom_validation_rules_endpoint_revalidates_and_updates_score():
    from fastapi.testclient import TestClient

    client = TestClient(backend_server.app)
    csv_bytes = (
        b"item_code,age,tier\n"
        b"A-01,25,Gold\n"
        b"A-02,150,Silver\n"
        b"INVALID,30,Bronze\n"
    )
    resp = client.post("/analyze", files={"file": ("members.csv", csv_bytes, "text/csv")})
    assert resp.status_code == 200
    base_score = resp.json()["quality_score"]

    rule_resp = client.post(
        "/validation/rules",
        json={
            "rules": [
                {"column": "age", "rule_type": "range", "min": 18, "max": 100},
                {"column": "item_code", "rule_type": "regex", "pattern": r"^A-\d{2}$"},
                {"column": "tier", "rule_type": "allowed_values", "allowed_values": "Gold,Silver"},
            ]
        },
    )
    assert rule_resp.status_code == 200
    data = rule_resp.json()
    assert data["quality_score"] < base_score
    assert any("Custom rule failed" in i["message"] and i["field"] == "age" for i in data["issues"])
    assert any("Custom rule failed" in i["message"] and i["field"] == "item_code" for i in data["issues"])
    assert any("Custom rule failed" in i["message"] and i["field"] == "tier" for i in data["issues"])


def test_b2b_title_and_phone_max_length_validation():
    df = pd.DataFrame([
        {
            "company": "Acme Corp",
            "title": "unknown",
            "email": "a@acme.com",
            "phone": "12345678901234567890",
            "domain": "acme.com",
            "website": "https://acme.com",
            "country": "United States",
        }
    ])
    res = backend_server.process_dataframe_analysis(df)
    statuses = {(i["field"], i["status"]) for i in res["issues"]}
    assert ("title", "invalid") in statuses
    assert ("phone", "invalid") in statuses


def test_strong_validation_catches_high_distinct_typos_masked_pii_and_avoids_dilution():
    # Build a 20-column dataset with >80 distinct strings in department, masked PII leaks & reversed dates
    depts = []
    for i in range(500):
        if i < 410:
            depts.append(["Engineering", "Procurement", "Marketing", "Operations", "Sales"][i % 5])
        elif i < 495:
            # 85 unique lowercase/spaced/variant values so distinct_raw > 80
            depts.append(f"Support Unit {(i - 410)}")
        else:
            # 5 typos near dominant categories
            depts.append("Engideering")
    masked_names = [f"{chr(65 + (i % 26))}**** {chr(65 + ((i * 3) % 26))}******" for i in range(500)]
    masked_names[10] = "z**** Y****k**"  # leaked lowercase/character inside mask

    rows = []
    for i in range(500):
        row = {
            "masked_name": masked_names[i],
            "department": depts[i],
            "start_date": "2024-03-01",
            "end_date": "2024-01-01" if i % 5 == 0 else "2024-06-01",  # 20% rows have chronological conflict
        }
        for c in range(16):
            row[f"metric_{c}"] = 100 + c + (i % 7)
        rows.append(row)

    df = pd.DataFrame(rows)
    res = backend_server.process_dataframe_analysis(df)
    flagged = {(i["field"], i["status"]) for i in res["issues"]}

    assert ("department", "invalid") in flagged
    assert ("masked_name", "invalid") in flagged
    assert ("end_date", "invalid") in flagged

    # Row-aware validity blending prevents 20-column dilution to ~99% even with zero missing/duplicate rows
    assert res["metrics"]["validity_score"] < 0.92
    assert res["quality_score"] < 97.0

    # Typo in department ('Engideering' -> 'Engineering', canonicalized to job_function or department) gets auto-fixed
    suggs_by_row = {item["row"]: item["suggestions"] for item in res["suggestions"]}
    fix = suggs_by_row[495].get("job_function") or suggs_by_row[495].get("department")
    assert fix is not None
    assert fix["corrected"] == "Engineering"


def test_full_dataset_vectorized_cleaner_cleans_all_rows_and_merges_duplicates():
    from app.cleaner import clean_dataframe_full

    rows = []
    # Build >1,200 rows so cleaning is verified beyond the old 1,000-row cap
    for i in range(1250):
        rows.append({
            "company": f"  Acme Corp {i % 400}  ",
            "email": f"USER{i % 400}@ACME{i % 20}.COM" if i % 10 != 0 else "N/A",
            "domain": None if i % 5 == 0 else f"https://www.acme{i % 20}.com/",
            "website": f"acme{i % 20}.com",
            "country": "usa" if i % 2 == 0 else "uk",
            "department": "Engideering" if i == 1245 else ["Engineering", "Marketing", "Sales"][i % 3],
            "budget": "$25,000" if i % 8 == 0 else "15000",
            "joined_date": "01/15/2024" if i % 9 == 0 else "2024-03-01",
            "active_flag": "Y" if i % 7 == 0 else ("Yes" if i % 2 == 0 else "No"),
        })
    # Inject exact duplicate & missing-fill donor pair
    rows[1] = {**rows[0], "domain": None}
    rows[2] = {**rows[0], "domain": "acme0.com", "budget": "$25,000"}

    df = pd.DataFrame(rows)
    cleaned, summary = clean_dataframe_full(df)

    assert len(cleaned) < len(df)
    assert summary["duplicates_removed"] >= 1
    assert summary["cells_cleaned"] > 1200
    assert cleaned.loc[0, "country"] in {"United States", "United Kingdom"}
    assert "Engideering" not in cleaned["department"].dropna().values
    assert all(str(w).startswith("https://") for w in cleaned["website"].dropna())
    assert all(not str(b).startswith("$") for b in cleaned["budget"].dropna())
    assert all("/" not in str(d) for d in cleaned["joined_date"].dropna())
    assert set(cleaned["active_flag"].dropna().unique()).issubset({"Yes", "No"})


def test_clean_and_reset_endpoints_rescore_and_update_pdf():
    from fastapi.testclient import TestClient

    client = TestClient(backend_server.app)
    rows = []
    for i in range(40):
        rows.append({
            "company": f"Org {i}" if i > 0 else "  Org 0  ",
            "email": f"CONTACT{i}@ORG{i}.COM",
            "website": f"org{i}.com",
            "country": "usa",
            "tier": "Enterprise" if i % 2 == 0 else "Growth",
            "revenue": "10000",
        })
    rows[1]["revenue"] = "$12,500"
    rows[2]["tier"] = "Enterprse"
    rows[3]["email"] = "unknown"
    rows.append(dict(rows[10]))  # exact duplicate

    csv_bytes = pd.DataFrame(rows).to_csv(index=False).encode("utf-8")
    analyze_resp = client.post("/analyze", files={"file": ("dirty_accounts.csv", csv_bytes, "text/csv")})
    assert analyze_resp.status_code == 200
    raw_payload = analyze_resp.json()
    raw_score = raw_payload["quality_score"]
    assert raw_payload["is_cleaned"] is False

    clean_resp = client.post("/clean", json={"deduplicate": True, "normalize_text": True, "standardize_types": True, "standardize_b2b": True})
    assert clean_resp.status_code == 200
    clean_payload = clean_resp.json()
    assert clean_payload["is_cleaned"] is True
    assert clean_payload["rows"] < raw_payload["rows"]
    assert clean_payload["quality_score"] > raw_score
    assert clean_payload["cleaning_summary"]["score_delta"] > 0
    assert clean_payload["cleaning_summary"]["cells_cleaned"] > 0

    pdf_resp = client.post("/export", json={"format": "pdf"})
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")

    reset_resp = client.post("/clean/reset")
    assert reset_resp.status_code == 200
    reset_payload = reset_resp.json()
    assert reset_payload["is_cleaned"] is False
    assert reset_payload["rows"] == raw_payload["rows"]
    assert reset_payload["quality_score"] == raw_score


def test_global_iso_countries_phone_extensions_and_xlsx_roundtrip_export():
    from io import BytesIO
    from fastapi.testclient import TestClient

    client = TestClient(backend_server.app)
    df = pd.DataFrame([
        {
            "company": "Alpha Systems",
            "email": "INFO@ALPHA.COM",
            "phone": "274.188.8773x41185",
            "domain": "alpha.com",
            "website": "https://alpha.com",
            "country": "Eritrea",
        },
        {
            "company": "Polar Research Ltd",
            "email": "ops@polar.org",
            "phone": "+1-223-666-5313x4530",
            "domain": "polar.org",
            "website": "https://polar.org",
            "country": "Antarctica (the territory South of 60 deg S)",
        },
    ])

    xlsx_in = BytesIO()
    with pd.ExcelWriter(xlsx_in, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
    xlsx_in.seek(0)

    analyze_resp = client.post(
        "/analyze",
        files={
            "file": (
                "global leads.xlsx",
                xlsx_in.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert analyze_resp.status_code == 200
    payload = analyze_resp.json()
    invalid_or_review = [
        i for i in payload["issues"] if i.get("status") in {"invalid", "needs_review"}
    ]
    assert invalid_or_review == []

    clean_resp = client.post("/clean", json={})
    assert clean_resp.status_code == 200

    export_resp = client.post("/export", json={"format": "xlsx"})
    assert export_resp.status_code == 200
    assert (
        export_resp.headers.get("content-type", "")
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert 'filename="global_leads_cleaned_data.xlsx"' in export_resp.headers.get("content-disposition", "")

    roundtrip_df = pd.read_excel(BytesIO(export_resp.content), engine="openpyxl")
    assert len(roundtrip_df) == 2
    assert roundtrip_df.loc[0, "email"] == "info@alpha.com"
    assert roundtrip_df.loc[1, "country"] == "Antarctica"


def test_stronger_cleaner_handles_number_words_corrupt_tokens_dates_contacts_and_masked_pii():
    from app.cleaner import clean_dataframe_full

    rows = []
    for i in range(30):
        rows.append({
            "company": "acme corp" if i == 0 else (f"Beta **Labs** {i}" if i == 1 else f"Org {i} Inc"),
            "email": "mailto:ALICE@GMAIL.CON" if i == 0 else (f"user{i}@company{i}.com" if i != 2 else f"bob{i} @org{i}.cmo"),
            "phone": "(555) 123-4567" if i == 0 else f"+1-223-666-{5000 + i}x{100 + i}",
            "domain": None if i == 2 else f"org{i}.com",
            "website": None if i == 3 else f"https://org{i}.com",
            "owner_rep": "g**** r*******" if i == 0 else f"A**** B*******",
            "headcount": "forty" if i == 0 else ("$1.5k" if i == 1 else ("error" if i == 2 else 100 + i)),
            "joined_date": "Jan 15, 2024" if i == 0 else ("invalid_dt" if i == 1 else "2024-03-01"),
            "flag_active": "maybe" if i == 0 else ("Yes" if i % 2 == 0 else "No"),
        })

    df = pd.DataFrame(rows)
    cleaned, summary = clean_dataframe_full(df)

    assert cleaned.loc[0, "company"] == "Acme Corp"
    assert cleaned.loc[1, "company"] == "Beta Labs 1"
    assert cleaned.loc[0, "email"] == "alice@gmail.com"
    assert cleaned.loc[2, "email"] == "bob2@org2.com"
    assert cleaned.loc[2, "domain"] == "org2.com"
    assert cleaned.loc[3, "website"] == "https://org3.com"
    assert cleaned.loc[0, "phone"] == "5551234567"
    assert cleaned.loc[5, "phone"] == "12236665005 x105"
    assert cleaned.loc[0, "owner_rep"] == "G**** R*******"
    assert int(cleaned.loc[0, "headcount"]) == 40
    assert int(cleaned.loc[1, "headcount"]) == 1500
    assert pd.isna(cleaned.loc[2, "headcount"])
    assert cleaned.loc[0, "joined_date"] == "2024-01-15"
    assert pd.isna(cleaned.loc[1, "joined_date"])
    assert pd.isna(cleaned.loc[0, "flag_active"])
    assert summary["cells_cleaned"] > 40
