import json

import pandas as pd

from app.data_profiler import profile_dataframe
from app.data_quality_agent import DataQualityAgent


def test_exact_column_mapping():
    profile = profile_dataframe(pd.DataFrame({"company": ["Acme"], "email": ["a@acme.com"]}))
    assert profile["schema"]["company"]["source_column"] == "company"
    assert profile["schema"]["email"]["source_column"] == "email"
    assert profile["schema"]["company"]["mapping_method"] == "alias"


def test_business_aliases_map_to_expected_fields():
    profile = profile_dataframe(pd.DataFrame({
        "organization_name": ["Acme"],
        "contact_email": ["a@acme.com"],
        "mobile_number": ["5551234567"],
        "website_url": ["https://acme.com"],
    }))
    assert profile["schema"]["company"]["source_column"] == "organization_name"
    assert profile["schema"]["email"]["source_column"] == "contact_email"
    assert profile["schema"]["phone"]["source_column"] == "mobile_number"
    assert profile["schema"]["website"]["source_column"] == "website_url"


def test_content_based_email_detection():
    profile = profile_dataframe(pd.DataFrame({"primary_contact": ["a@acme.com", "b@beta.org"]}))
    assert profile["schema"]["email"]["source_column"] == "primary_contact"
    assert profile["schema"]["email"]["mapping_method"] == "content"


def test_content_based_phone_detection():
    profile = profile_dataframe(pd.DataFrame({"dial_value": ["5551234567", "+1 555 123 4568"]}))
    assert profile["schema"]["phone"]["source_column"] == "dial_value"


def test_column_statistics_include_nulls_distinctness_and_uniqueness():
    profile = profile_dataframe(pd.DataFrame({"values": ["a", "a", None, "b"]}))
    column = profile["columns"][0]
    assert column["null_count"] == 1
    assert column["null_percentage"] == 25.0
    assert column["non_null_count"] == 3
    assert column["distinct_count"] == 2
    assert column["uniqueness_ratio"] == 0.6667
    assert column["cardinality"] == "low"


def test_constant_and_low_cardinality_columns_are_flagged():
    profile = profile_dataframe(pd.DataFrame({"constant": ["x", "x", "x"], "status": ["new", "new", "old"]}))
    constant, status = profile["columns"]
    assert constant["is_constant"] is True
    assert constant["is_low_cardinality"] is True
    assert status["is_constant"] is False
    assert status["is_low_cardinality"] is True
    assert any(w["type"] == "constant_column" for w in profile["warnings"])
    assert any(w["type"] == "low_cardinality_column" for w in profile["warnings"])


def test_identifier_candidates_are_probabilistic():
    profile = profile_dataframe(pd.DataFrame({"customer_id": ["c1", "c2", "c3"], "status": ["new", "new", "new"]}))
    candidate = next(item for item in profile["identifier_candidates"] if item["column"] == "customer_id")
    assert candidate["confidence"] >= 0.9
    assert candidate["reason"] == "high uniqueness and low missingness"


def test_unknown_and_risky_columns_are_not_aggressively_mapped():
    profile = profile_dataframe(pd.DataFrame({"company_revenue": [10, 20], "contact_name": ["A", "B"], "location": ["West", "East"]}))
    assert profile["schema"]["company"] is None
    assert profile["schema"]["country"] is None
    assert any(w["type"] == "unmapped_business_column" for w in profile["warnings"])


def test_missing_expected_fields_are_profile_metadata():
    profile = profile_dataframe(pd.DataFrame({"company": ["Acme"]}))
    assert "email" in profile["missing_expected_fields"]
    assert any(w["type"] == "missing_expected_field" for w in profile["warnings"])


def test_empty_dataframe_is_safe():
    profile = profile_dataframe(pd.DataFrame())
    assert profile["row_count"] == 0
    assert profile["column_count"] == 0
    assert profile["columns"] == []
    assert any(w["type"] == "empty_dataset" for w in profile["warnings"])
    assert any(w["type"] == "no_columns" for w in profile["warnings"])


def test_mixed_types_are_detected_without_trusting_dtype():
    profile = profile_dataframe(pd.DataFrame({"mixed_value": [1, "unknown", 2.5]}))
    assert profile["columns"][0]["inferred_type"] == "mixed"


def test_profile_is_json_serializable():
    profile = profile_dataframe(pd.DataFrame({"created": pd.to_datetime(["2025-01-01"]), "value": [1]}))
    json.dumps(profile)


def test_agent_and_existing_quality_fields_remain_compatible():
    result = DataQualityAgent(pd.DataFrame({
        "company": ["Acme"],
        "email": ["a@acme.com"],
        "phone": ["5551234567"],
        "domain": ["acme.com"],
        "website": ["https://acme.com"],
        "country": ["United States"],
        "title": ["Engineer"],
    })).analyze()
    assert isinstance(result["profile"], dict)
    for field in ("issues", "duplicates", "suggestions", "metrics", "quality_score", "completeness_score", "validity_score", "uniqueness_score", "consistency_score"):
        assert field in result
