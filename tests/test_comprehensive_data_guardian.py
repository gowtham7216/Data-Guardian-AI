import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backend_server
from app.cleaner import clean_dataframe_full
from app.data_quality_agent import DataQualityAgent, QUALITY_SCORE_WEIGHTS
from app.deduplicator import find_duplicates
from app.validator import (
    _field_status_for_country,
    _field_status_for_email,
    _field_status_for_phone,
    _field_status_for_website,
    _universal_column_masks,
    summarize_validation_issues,
    validate_rows,
)


def test_missing_value_detection_separate_from_invalid():
    df = pd.DataFrame([
        {
            "company": None,
            "title": "Engineer",
            "email": "unknown",
            "phone": "N/A",
            "domain": "acme.com",
            "website": "https://acme.com",
            "country": "India",
        },
        {
            "company": "Beta Corp",
            "title": "Analyst",
            "email": "not-an-email",
            "phone": "++--123",
            "domain": "bad domain",
            "website": "ht!tp:/bad-url",
            "country": "12345",
        },
    ])
    issues = validate_rows(df)
    statuses = {(i["row"], i["field"]): i["status"] for i in issues}
    assert statuses[(0, "company")] == "missing"
    assert statuses[(0, "email")] == "missing"
    assert statuses[(0, "phone")] == "missing"
    assert statuses[(1, "email")] == "invalid"
    assert statuses[(1, "phone")] == "invalid"
    assert statuses[(1, "domain")] == "invalid"
    assert statuses[(1, "website")] == "invalid"
    assert statuses[(1, "country")] == "invalid"


def test_email_validation():
    assert _field_status_for_email("info@acme.example") is None
    assert _field_status_for_email("INFO@ACME.COM")["status"] == "corrected"
    assert _field_status_for_email("not-an-email")["status"] == "invalid"
    assert _field_status_for_email("user@bad..domain.com")["status"] == "invalid"
    assert _field_status_for_email("unknown")["status"] == "missing"


def test_international_phone_validation():
    # Legitimate international E.164 & 7-15 digit phones should be valid
    assert _field_status_for_phone("+1 00064584") is None
    assert _field_status_for_phone("+91 00200000") is None
    assert _field_status_for_phone("+44 00050000") is None
    assert _field_status_for_phone("+65 12345678") is None
    assert _field_status_for_phone("5551234567") is None
    assert _field_status_for_phone("5551234567 x102") is None
    # Messy punctuation is fixable
    assert _field_status_for_phone("(555) 123-4567")["status"] == "corrected"
    # Short / malformed / overlong phones are invalid
    assert _field_status_for_phone("++--123")["status"] == "invalid"
    assert _field_status_for_phone("abc-def")["status"] == "invalid"
    assert _field_status_for_phone("12345678901234567890")["status"] == "invalid"


def test_url_validation():
    assert _field_status_for_website("https://www.acme.example") is None
    assert _field_status_for_website("http://sub.acme.co.uk/about?ref=1") is None
    assert _field_status_for_website("www.acme.example")["status"] == "corrected"
    assert _field_status_for_website("ht!tp:/bad-url")["status"] == "invalid"
    assert _field_status_for_website("not a url")["status"] == "invalid"


def test_country_normalization():
    assert _field_status_for_country("India") is None
    assert _field_status_for_country("IN")["status"] == "corrected"
    assert _field_status_for_country("USA")["status"] == "corrected"
    assert _field_status_for_country("UK")["status"] == "corrected"
    assert _field_status_for_country("UNITED KINGDOM")["status"] == "corrected"

    df = pd.DataFrame({
        "company": ["Acme Ltd", "Beta Ltd", "Gamma Ltd"],
        "country": ["IN", "USA", "UNITED KINGDOM"],
    })
    cleaned, _ = clean_dataframe_full(df)
    assert cleaned["country"].tolist() == ["India", "United States", "United Kingdom"]


def test_date_normalization():
    df = pd.DataFrame({
        "last_updated": ["2025-11-09", "2026/12/16", "16/12/2026", "12-16-2026", "2024-01-15"],
        "notes": ["a", "b", "c", "d", "e"],
    })
    cleaned, summary = clean_dataframe_full(df)
    assert cleaned["last_updated"].tolist() == [
        "2025-11-09",
        "2026-12-16",
        "2026-12-16",
        "2026-12-16",
        "2024-01-15",
    ]
    assert summary["types_standardized"] >= 3


def test_invalid_numerical_and_year_values_while_accepting_currency():
    df = pd.DataFrame({
        "annual_revenue": ["12700800.0", "$352,000", "$1,418,040", "-50000", "unknown"],
        "employee_count": ["420", "7800", "160", "-5", "unknown"],
        "founded_year": ["2007", "2021", "2022", "2200", "unknown"],
        "postal_code": ["M5H 2N2", "530-0001", "10115", "###INVALID###", "400001"],
    })
    m_rev, inv_rev = _universal_column_masks(df["annual_revenue"], "annual_revenue")
    assert m_rev.tolist() == [False, False, False, False, True]
    assert inv_rev.tolist() == [False, False, False, True, False]  # $352,000 is valid, -50000 is invalid

    m_emp, inv_emp = _universal_column_masks(df["employee_count"], "employee_count")
    assert m_emp.tolist() == [False, False, False, False, True]
    assert inv_emp.tolist() == [False, False, False, True, False]

    m_yr, inv_yr = _universal_column_masks(df["founded_year"], "founded_year")
    assert m_yr.tolist() == [False, False, False, False, True]
    assert inv_yr.tolist() == [False, False, False, True, False]  # 2200 invalid

    m_pc, inv_pc = _universal_column_masks(df["postal_code"], "postal_code")
    assert inv_pc.tolist() == [False, False, False, True, False]


def test_exact_fuzzy_and_false_positive_duplicate_detection():
    df = pd.DataFrame([
        # 0 & 1: exact duplicate (casing variation)
        {
            "company_name": "Pinnacle Solutions LLC",
            "company_email": "info@pinnacle1.example",
            "contact_phone": "+1 00010001",
            "domain": "pinnacle1.example",
            "website": "https://www.pinnacle1.example",
            "country": "United States",
        },
        {
            "company_name": "pinnacle solutions llc",
            "company_email": "info@pinnacle1.example",
            "contact_phone": "+1 00010001",
            "domain": "pinnacle1.example",
            "website": "https://www.pinnacle1.example",
            "country": "United States",
        },
        # 2 & 3: fuzzy duplicate (suffix + singular/plural variation sharing domain)
        {
            "company_name": "Deltawave Analytics Private Limited",
            "company_email": "info@deltawave2.example",
            "contact_phone": "+91 00020002",
            "domain": "deltawave2.example",
            "website": "https://www.deltawave2.example",
            "country": "India",
        },
        {
            "company_name": "Deltawave Analytic Pvt Ltd",
            "company_email": "info@deltawave2.example",
            "contact_phone": "+91 00020002",
            "domain": "deltawave2.example",
            "website": "https://www.deltawave2.example",
            "country": "IN",
        },
        # 4: Distinct company with identical base name but completely different domain/email/phone
        {
            "company_name": "Pinnacle Solutions LLC",
            "company_email": "info@pinnacle999.example",
            "contact_phone": "+49 00099999",
            "domain": "pinnacle999.example",
            "website": "https://www.pinnacle999.example",
            "country": "Germany",
        },
    ])
    dups = find_duplicates(df)
    pairs = {(min(p["row_1"], p["row_2"]), max(p["row_1"], p["row_2"])): p for p in dups}
    assert (0, 1) in pairs
    assert pairs[(0, 1)]["match_type"] == "exact"
    assert pairs[(0, 1)]["classification"] == "duplicate"

    assert (2, 3) in pairs
    assert pairs[(2, 3)]["match_type"] == "fuzzy"
    assert pairs[(2, 3)]["classification"] == "duplicate"
    assert "match_reason" in pairs[(2, 3)]

    # Distinct company (row 4) must NOT be falsely flagged against rows 0/1
    assert (0, 4) not in pairs
    assert (1, 4) not in pairs


def test_quality_scoring_dimensions_and_overall_math():
    df = pd.DataFrame([
        {
            "company": "Aster Innovations Limited",
            "title": "Director",
            "email": "info@asterinnovations100.example",
            "phone": "+1 00010000",
            "domain": "asterinnovations100.example",
            "website": "https://www.asterinnovations100.example",
            "country": "Canada",
        },
        {
            "company": "Juniper Digital Pte Ltd",
            "title": "Manager",
            "email": "info@juniperdigital200.example",
            "phone": "+81 00020000",
            "domain": "juniperdigital200.example",
            "website": "https://www.juniperdigital200.example",
            "country": "Japan",
        },
    ])
    res = DataQualityAgent(df).analyze()
    assert res["completeness_score"] == 1.0
    assert res["validity_score"] == 1.0
    assert res["uniqueness_score"] == 1.0
    assert res["consistency_score"] == 1.0
    assert res["metrics"]["clean_rows"] == 2
    assert res["metrics"]["affected_rows"] == 0

    expected = round(
        100.0
        * (
            QUALITY_SCORE_WEIGHTS["completeness"] * res["completeness_score"]
            + QUALITY_SCORE_WEIGHTS["validity"] * res["validity_score"]
            + QUALITY_SCORE_WEIGHTS["uniqueness"] * res["uniqueness_score"]
            + QUALITY_SCORE_WEIGHTS["consistency"] * res["consistency_score"]
        ),
        2,
    )
    assert res["quality_score"] == expected


def test_row_level_clean_vs_affected_classification():
    df = pd.DataFrame([
        # Row 0: clean (only a safe formatting suggestion on country="USA")
        {
            "company": "Meridian Technologies GmbH",
            "title": "CTO",
            "email": "cto@meridian1.example",
            "phone": "+49 00010001",
            "domain": "meridian1.example",
            "website": "https://www.meridian1.example",
            "country": "USA",
            "postal_code": "10115",
        },
        # Row 1: has BOTH missing email AND invalid postal_code -> still counts as 1 affected row!
        {
            "company": "Westbridge Works Pvt Ltd",
            "title": "CEO",
            "email": None,
            "phone": "+91 00020002",
            "domain": "westbridge2.example",
            "website": "https://www.westbridge2.example",
            "country": "India",
            "postal_code": "###INVALID###",
        },
    ])
    res = DataQualityAgent(df).analyze()
    assert res["metrics"]["total_rows"] == 2
    assert res["metrics"]["clean_rows"] == 1
    assert res["metrics"]["affected_rows"] == 1
    assert res["metrics"]["clean_rows"] + res["metrics"]["affected_rows"] == 2


def test_autoclean_preserves_original_generates_changelog_and_exports_csv_json():
    raw_df = pd.DataFrame([
        {
            "Company_Name": "  aster dynamics limited  ",
            "Company_Email": "INFO@ASTER1.EXAMPLE",
            "Contact_Phone": "+1 00010001",
            "Domain": "aster1.example",
            "Website": "www.aster1.example",
            "Country": "IN",
            "Last_Updated": "16/12/2026",
            "Annual_Revenue": "$250,000",
        },
        {
            "Company_Name": "aster dynamics limited",
            "Company_Email": "info@aster1.example",
            "Contact_Phone": "+1 00010001",
            "Domain": "aster1.example",
            "Website": "https://www.aster1.example",
            "Country": "India",
            "Last_Updated": "2026-12-16",
            "Annual_Revenue": "250000",
        },
        {
            "Company_Name": "Beta Corp",
            "Company_Email": "contact@unrelated.example",
            "Contact_Phone": "+44 00020002",
            "Domain": "mismatch.example",
            "Website": "https://www.beta2.example",
            "Country": "UK",
            "Last_Updated": "2026-12-15",
            "Annual_Revenue": "100000",
        },
    ])
    raw_snapshot = raw_df.copy(deep=True)

    client = TestClient(backend_server.app)

    # 1. JSON upload -> Clean -> JSON export
    json_bytes = raw_df.to_json(orient="records").encode("utf-8")
    r_up = client.post("/analyze", files={"file": ("accounts.json", json_bytes, "application/json")})
    assert r_up.status_code == 200
    assert raw_df.equals(raw_snapshot)

    # Confirm schema mapping explicitly
    r_conf = client.post(
        "/schema/confirm",
        json={
            "mapping": {
                "company": "company_name",
                "email": "company_email",
                "phone": "contact_phone",
                "domain": "domain",
                "website": "website",
                "country": "country",
            }
        },
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["confirmed_mapping"]["company"]["status"] == "confirmed"

    r_reval = client.post("/schema/revalidate")
    assert r_reval.status_code == 200
    assert r_reval.json()["schema_mapping"]["company"]["status"] == "confirmed"

    r_clean = client.post("/clean", json={})
    assert r_clean.status_code == 200
    clean_payload = r_clean.json()
    assert clean_payload["is_cleaned"] is True
    assert clean_payload["cleaning_summary"]["change_log_count"] > 0
    assert clean_payload["cleaning_summary"]["manual_review_count"] >= 1  # Beta Corp mismatch flagged for review!

    r_log = client.get("/clean/changelog")
    assert r_log.status_code == 200
    changelog = r_log.json()["change_log"]
    assert len(changelog) > 0
    sample_entry = changelog[0]
    for k in ("row_id", "column", "original_value", "corrected_value", "reason", "correction_type", "confidence", "review_status"):
        assert k in sample_entry

    r_json_exp = client.post("/export", json={"format": "json"})
    assert r_json_exp.status_code == 200
    exported_records = json.loads(r_json_exp.content.decode("utf-8"))
    assert len(exported_records) == 2  # Duplicate merged/dropped
    assert list(exported_records[0].keys()) == list(backend_server.GLOBAL_RAW_DF.columns)
    assert exported_records[0]["country"] == "India"
    assert exported_records[0]["website"].startswith("https://")
    # Uncertain mismatch on Beta Corp must NOT be invented/overwritten
    assert exported_records[1]["domain"] == "mismatch.example"
    assert exported_records[1]["company_email"] == "contact@unrelated.example"

    # 2. CSV export preserves columns and cleaned values
    r_csv_exp = client.post("/export", json={"format": "csv"})
    assert r_csv_exp.status_code == 200
    csv_df = pd.read_csv(pd.io.common.BytesIO(r_csv_exp.content))
    assert len(csv_df) == 2
    assert list(csv_df.columns) == list(backend_server.GLOBAL_RAW_DF.columns)
    assert csv_df.loc[0, "country"] == "India"
