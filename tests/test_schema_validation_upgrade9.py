import asyncio
import json

import pandas as pd
import pytest

import backend_server
import app.data_quality_agent as agent_module
from app.data_quality_agent import DataQualityAgent
from app.schema_canonicalizer import SchemaCanonicalizationError, canonicalize_confirmed_mapping
from app.schema_mapping import suggested_mapping
from app.validator import validate_rows


def mapping_entry(source_column, status="confirmed"):
    return {"source_column": source_column, "status": status, "confidence": 0.95}


def schema_mapping(**entries):
    return {field: mapping_entry(source, status) for field, value in entries.items() for source, status in [value if isinstance(value, tuple) else (value, "confirmed")]}


def test_confirmed_company_mapping_works():
    df = pd.DataFrame({"organization_name": ["", "Acme"]})
    result = canonicalize_confirmed_mapping(df, schema_mapping(company="organization_name"))
    issues = validate_rows(result)
    assert any(issue["field"] == "company" and issue["status"] == "missing" for issue in issues)


def test_confirmed_email_mapping_works():
    result = canonicalize_confirmed_mapping(pd.DataFrame({"contact_email": ["invalid"]}), schema_mapping(email="contact_email"))
    assert any(issue["field"] == "email" and issue["status"] == "invalid" for issue in validate_rows(result))


def test_confirmed_phone_mapping_works():
    result = canonicalize_confirmed_mapping(pd.DataFrame({"mobile_number": ["abc"]}), schema_mapping(phone="mobile_number"))
    assert any(issue["field"] == "phone" and issue["status"] == "invalid" for issue in validate_rows(result))


def test_confirmed_domain_mapping_works():
    result = canonicalize_confirmed_mapping(pd.DataFrame({"company_domain": ["bad domain"]}), schema_mapping(domain="company_domain"))
    assert any(issue["field"] == "domain" and issue["status"] == "invalid" for issue in validate_rows(result))


def test_confirmed_website_mapping_works():
    result = canonicalize_confirmed_mapping(pd.DataFrame({"company_url": ["bad url"]}), schema_mapping(website="company_url"))
    assert any(issue["field"] == "website" and issue["status"] == "invalid" for issue in validate_rows(result))


def test_confirmed_country_mapping_works():
    result = canonicalize_confirmed_mapping(pd.DataFrame({"nation": ["123"]}), schema_mapping(country="nation"))
    assert any(issue["field"] == "country" and issue["status"] == "invalid" for issue in validate_rows(result))


def test_invalid_source_matches_equivalent_canonical_validation():
    source_df = pd.DataFrame({"contact_email": ["john@"]})
    mapped = canonicalize_confirmed_mapping(source_df, schema_mapping(email="contact_email"))
    canonical = pd.DataFrame({"email": ["john@"]})
    mapped_issue = validate_rows(mapped)[0]
    canonical_issue = validate_rows(canonical)[0]
    assert mapped_issue["field"] == canonical_issue["field"] == "email"
    assert mapped_issue["status"] == canonical_issue["status"] == "invalid"
    assert mapped_issue["message"] == canonical_issue["message"]


@pytest.mark.parametrize("status", ["suggested", "review_required", "rejected", "unmapped"])
def test_non_confirmed_mappings_are_not_applied(status):
    df = pd.DataFrame({"contact_email": ["invalid"]})
    result = canonicalize_confirmed_mapping(df, schema_mapping(email=("contact_email", status)))
    assert "email" not in result.columns
    assert validate_rows(result) == []


def test_existing_canonical_column_is_never_overwritten():
    df = pd.DataFrame({"company": ["Canonical"], "organization_name": ["Source"]})
    result = canonicalize_confirmed_mapping(df, schema_mapping(company="organization_name"))
    assert result["company"].tolist() == ["Canonical"]
    assert result.attrs["schema_canonicalization_warnings"][0]["type"] == "canonical_column_preserved"


def test_original_dataframe_and_index_are_unchanged():
    df = pd.DataFrame({"organization_name": ["Acme"], "contact_email": ["a@acme.com"]}, index=[10])
    before = df.copy(deep=True)
    result = canonicalize_confirmed_mapping(df, schema_mapping(company="organization_name", email="contact_email"))
    assert df.equals(before)
    assert list(df.columns) == ["organization_name", "contact_email"]
    assert result.index.tolist() == [10]
    assert df.index.tolist() == [10]


def test_duplicate_detection_receives_original_dataframe(monkeypatch):
    captured = {}

    def fake_duplicates(frame):
        captured["columns"] = list(frame.columns)
        return []

    monkeypatch.setattr(agent_module, "find_duplicates", fake_duplicates)
    df = pd.DataFrame({"organization_name": ["Acme"], "contact_email": ["a@acme.com"]})
    DataQualityAgent(df, confirmed_schema_mapping=schema_mapping(company="organization_name", email="contact_email")).analyze()
    assert captured["columns"] == ["organization_name", "contact_email"]


def test_empty_dataframe_is_safe():
    result = canonicalize_confirmed_mapping(pd.DataFrame(), schema_mapping(company="company"))
    assert result.empty
    assert list(result.columns) == []


def test_missing_source_column_is_rejected():
    with pytest.raises(SchemaCanonicalizationError):
        canonicalize_confirmed_mapping(pd.DataFrame({"other": [1]}), schema_mapping(company="missing"))


def test_malformed_mapping_is_rejected():
    with pytest.raises(SchemaCanonicalizationError):
        canonicalize_confirmed_mapping(pd.DataFrame({"company": ["Acme"]}), {"company": "company"})


def test_duplicate_source_columns_are_rejected():
    mapping = schema_mapping(company="source", email="source")
    with pytest.raises(SchemaCanonicalizationError):
        canonicalize_confirmed_mapping(pd.DataFrame({"source": ["value"]}), mapping)


def test_canonical_dataset_without_mapping_behaves_as_before():
    df = pd.DataFrame({"email": ["john@"]})
    assert DataQualityAgent(df).analyze()["issues"] == validate_rows(df)


def test_no_llm_calls_are_introduced(monkeypatch):
    monkeypatch.setattr(agent_module, "call_llama", lambda prompt: (_ for _ in ()).throw(AssertionError("LLM called")))
    df = pd.DataFrame({"contact_email": ["john@example.com"]})
    result = DataQualityAgent(df, confirmed_schema_mapping=schema_mapping(email="contact_email")).analyze()
    assert result["metrics"]["llm_metrics"]["llm_call_count"] == 0


def test_confirmed_mapping_is_used_by_subsequent_revalidation():
    async def run():
        backend_server.GLOBAL_DF = pd.DataFrame({"contact_email": ["john@"]})
        profile = backend_server.profile_dataframe(backend_server.GLOBAL_DF)
        backend_server.GLOBAL_DF.attrs["schema_mapping"] = {
            "email": mapping_entry("contact_email"),
        }
        response = await backend_server.revalidate_with_schema_mapping()
        assert any(issue["field"] == "email" and issue["status"] == "invalid" for issue in response["issues"])
    asyncio.run(run())


def test_rejected_mapping_remains_unapplied_after_revalidation():
    async def run():
        backend_server.GLOBAL_DF = pd.DataFrame({"contact_email": ["john@"]})
        backend_server.GLOBAL_DF.attrs["schema_mapping"] = {
            "email": mapping_entry("contact_email", "rejected"),
        }
        response = await backend_server.revalidate_with_schema_mapping()
        assert not any(issue["field"] == "email" for issue in response["issues"])
    asyncio.run(run())


def test_schema_aware_result_is_json_serializable():
    df = pd.DataFrame({"contact_email": ["john@"]})
    result = DataQualityAgent(df, confirmed_schema_mapping=schema_mapping(email="contact_email")).analyze()
    json.dumps(result)
