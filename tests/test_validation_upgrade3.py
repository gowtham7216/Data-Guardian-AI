import pandas as pd

from app.validator import validate_rows, summarize_validation_issues


VALID_CASE = pd.DataFrame([
    {
        "company": "Acme Corp",
        "title": "Senior Analyst",
        "email": "john@example.com",
        "phone": "5551234567",
        "domain": "acme.com",
        "website": "https://acme.com",
        "country": "United States",
    }
])

MISSING_CASE = pd.DataFrame([
    {
        "company": "Northwind",
        "title": "",
        "email": None,
        "phone": None,
        "domain": None,
        "website": None,
        "country": "United States",
    }
])

INVALID_EMAIL_CASE = pd.DataFrame([
    {
        "company": "Alpha",
        "title": "Developer",
        "email": "john@",
        "phone": "5551112222",
        "domain": "alpha.com",
        "website": "https://alpha.com",
        "country": "US",
    }
])

INVALID_PHONE_CASE = pd.DataFrame([
    {
        "company": "Delta",
        "title": "Admin",
        "email": "admin@delta.com",
        "phone": "abc-def-ghij",
        "domain": "delta.com",
        "website": "https://delta.com",
        "country": "UK",
    }
])

INVALID_DOMAIN_CASE = pd.DataFrame([
    {
        "company": "Zeta",
        "title": "Manager",
        "email": "mgr@zeta.io",
        "phone": "5554443333",
        "domain": "bad domain",
        "website": "https://zeta.io",
        "country": "France",
    }
])

CORRECTABLE_CASE = pd.DataFrame([
    {
        "company": "  Acme Incorporated  ",
        "title": "Senior Engineer",
        "email": "INFO@ACME.COM",
        "phone": "(555) 123-4567",
        "domain": "https://www.acme.com",
        "website": "www.acme.com",
        "country": "usa",
    }
])

REVIEW_CASE = pd.DataFrame([
    {
        "company": "Ambiguous Global Group",
        "title": "VP Engineering",
        "email": "team@ambiguous.com",
        "phone": "5551117777",
        "domain": "ambiguous.com",
        "website": "https://ambiguous.com",
        "country": "USA",
    }
])

MIXED_CASE = pd.DataFrame([
    {
        "company": "Acme Corp",
        "title": "CEO",
        "email": "ceo@acme.com",
        "phone": "5550001111",
        "domain": "acme.com",
        "website": "https://acme.com",
        "country": "USA",
    },
    {
        "company": "",
        "title": "Engineer",
        "email": None,
        "phone": "abc",
        "domain": None,
        "website": "bad url",
        "country": "",
    },
])


def test_valid_record_has_no_issues():
    issues = validate_rows(VALID_CASE)
    assert issues == []


def test_missing_fields_are_marked_missing():
    issues = validate_rows(MISSING_CASE)
    statuses = {issue["field"]: issue["status"] for issue in issues}
    assert statuses["email"] == "missing"
    assert statuses["phone"] == "missing"
    assert statuses["domain"] == "missing"
    assert statuses["website"] == "missing"


def test_malformed_email_is_invalid_not_missing():
    issues = validate_rows(INVALID_EMAIL_CASE)
    assert any(issue["field"] == "email" and issue["status"] == "invalid" for issue in issues)


def test_invalid_phone_is_invalid():
    issues = validate_rows(INVALID_PHONE_CASE)
    assert any(issue["field"] == "phone" and issue["status"] == "invalid" for issue in issues)


def test_invalid_domain_is_invalid():
    issues = validate_rows(INVALID_DOMAIN_CASE)
    assert any(issue["field"] == "domain" and issue["status"] == "invalid" for issue in issues)


def test_safe_corrections_are_marked_corrected():
    issues = validate_rows(CORRECTABLE_CASE)
    statuses = {issue["field"]: issue["status"] for issue in issues}
    assert statuses["email"] == "corrected"
    assert statuses["domain"] == "corrected"
    assert statuses["website"] == "corrected"
    assert statuses["country"] == "corrected"


def test_uncertain_values_are_review_required():
    issues = validate_rows(REVIEW_CASE)
    assert any(issue["field"] == "company" and issue["status"] == "needs_review" for issue in issues)


def test_summary_counts_unique_rows_and_field_issues():
    issues = validate_rows(MIXED_CASE)
    summary = summarize_validation_issues(MIXED_CASE, issues)
    assert summary["total_rows"] == 2
    assert summary["affected_rows"] == 1
    assert summary["issue_count"] == 7
    assert summary["missing_fields"] >= 2
    assert summary["invalid_fields"] >= 2
    assert summary["severity_breakdown"]["high"] >= 1


def test_summary_tracks_field_breakdown():
    issues = validate_rows(MIXED_CASE)
    summary = summarize_validation_issues(MIXED_CASE, issues)
    assert "company" in summary["field_breakdown"]
    assert "email" in summary["field_breakdown"]
    assert "phone" in summary["field_breakdown"]
