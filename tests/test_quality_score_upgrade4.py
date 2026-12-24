import math

import pandas as pd

from app.data_quality_agent import DataQualityAgent


def _assert_finite_quality_payload(result):
    for key in [
        "quality_score",
        "completeness_score",
        "validity_score",
        "uniqueness_score",
        "consistency_score",
    ]:
        assert key in result, f"missing {key}"
        assert math.isfinite(float(result[key])), f"non-finite {key}={result[key]}"
        assert 0.0 <= float(result[key]) <= 100.0 if key == "quality_score" else 0.0 <= float(result[key]) <= 1.0, result

    metrics = result["metrics"]
    assert metrics["missing_field_count"] >= 0
    assert metrics["invalid_field_count"] >= 0
    assert metrics["corrected_field_count"] >= 0
    assert metrics["duplicate_rows"] >= 0
    assert metrics["duplicate_pairs"] >= 0
    assert metrics["consistency_issues"] >= 0


def test_quality_a_perfect_dataset_scores_high():
    df = pd.DataFrame([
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
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["completeness_score"] >= 0.99
    assert result["validity_score"] >= 0.99
    assert result["uniqueness_score"] >= 0.99
    assert result["quality_score"] >= 90.0


def test_quality_b_missing_values_do_not_penalize_validity():
    df = pd.DataFrame([
        {
            "company": "Northwind",
            "title": "Engineer",
            "email": None,
            "phone": None,
            "domain": None,
            "website": None,
            "country": "United States",
        }
    ])
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["completeness_score"] < 1.0
    assert result["validity_score"] >= 0.9, result
    assert result["metrics"]["missing_field_count"] >= 3


def test_quality_c_invalid_values_reduce_validity():
    df = pd.DataFrame([
        {
            "company": "Alpha",
            "title": "Developer",
            "email": "john@",
            "phone": "abc-def-ghij",
            "domain": "bad domain",
            "website": "bad url",
            "country": "US",
        }
    ])
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["validity_score"] < 1.0
    assert result["metrics"]["invalid_field_count"] >= 1


def test_quality_d_duplicate_rows_reduce_uniqueness():
    df = pd.DataFrame([
        {
            "company": "Acme Inc",
            "title": "Engineer",
            "email": "info@acme.com",
            "phone": "5550001111",
            "domain": "acme.com",
            "website": "https://acme.com",
            "country": "USA",
        },
        {
            "company": "Acme Incorporated",
            "title": "Engineer",
            "email": "info@acme.com",
            "phone": "5550001111",
            "domain": "acme.com",
            "website": "https://acme.com",
            "country": "United States",
        },
    ])
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["uniqueness_score"] < 1.0
    assert result["metrics"]["duplicate_pairs"] >= 1
    assert result["metrics"]["duplicate_rows"] >= 1


def test_quality_e_consistency_conflicts_reduce_consistency():
    df = pd.DataFrame([
        {
            "company": "Acme Corp",
            "title": "Engineer",
            "email": "info@beta.com",
            "phone": "5550001111",
            "domain": "acme.com",
            "website": "https://beta.com",
            "country": "United States",
        }
    ])
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["consistency_score"] < 1.0
    assert result["metrics"]["consistency_issues"] >= 1


def test_quality_f_mixed_dataset_has_multiple_lowered_scores():
    df = pd.DataFrame([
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
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    component_scores = [
        result["completeness_score"],
        result["validity_score"],
        result["uniqueness_score"],
        result["consistency_score"],
    ]
    assert sum(score < 1.0 for score in component_scores) >= 2, result
    assert result["quality_score"] < 100.0


def test_quality_g_no_supported_fields_is_safe():
    df = pd.DataFrame([
        {"notes": "hello", "other": "world"},
        {"notes": "again", "other": "again"},
    ])
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["quality_score"] >= 0.0
    assert result["metrics"]["missing_field_count"] >= 0


def test_quality_h_empty_dataset_is_safe():
    df = pd.DataFrame()
    result = DataQualityAgent(df).analyze()
    _assert_finite_quality_payload(result)
    assert result["quality_score"] >= 0.0
    assert result["metrics"]["total_rows"] == 0
