import asyncio
import json

import pandas as pd

import backend_server
from app.data_profiler import profile_dataframe
from app.schema_mapping import confirmed_mapping, suggested_mapping


def dataset():
    return pd.DataFrame({
        "organization_name": ["Acme", "Beta"],
        "contact_email": ["a@acme.com", "b@beta.com"],
        "mobile_number": ["5551234567", "5551234568"],
        "customer_id": ["c1", "c2"],
    })


def install_context(frame=None):
    backend_server.GLOBAL_DF = frame if frame is not None else dataset()
    profile = profile_dataframe(backend_server.GLOBAL_DF)
    backend_server.GLOBAL_DF.attrs["schema_mapping"] = suggested_mapping(profile)


def test_suggested_mapping_is_returned_and_high_confidence_is_suggested():
    mapping = suggested_mapping(profile_dataframe(dataset()))
    assert mapping["company"]["source_column"] == "organization_name"
    assert mapping["company"]["status"] == "suggested"
    assert mapping["company"]["confidence"] >= 0.85


def test_low_confidence_mapping_requires_review():
    profile = profile_dataframe(pd.DataFrame({"possible_company": ["Acme", "Beta"]}))
    profile["schema"]["company"] = {
        "source_column": "possible_company",
        "mapping_confidence": 0.5,
    }
    mapping = suggested_mapping(profile)
    assert mapping["company"]["status"] == "review_required"


def test_valid_mapping_can_be_confirmed():
    async def run():
        install_context()
        response = await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={
            "company": "organization_name",
            "email": "contact_email",
            "phone": "mobile_number",
        }))
        assert response["success"] is True
        assert response["confirmed_mapping"]["email"]["status"] == "confirmed"
    asyncio.run(run())


def test_invalid_source_and_business_field_are_rejected():
    async def run():
        install_context()
        missing = await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={"company": "missing"}))
        assert missing.status_code == 400
        invalid_field = await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={"not_a_field": "organization_name"}))
        assert invalid_field.status_code == 400
    asyncio.run(run())


def test_duplicate_source_assignments_are_rejected_safely():
    async def run():
        install_context()
        response = await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={
            "company": "organization_name",
            "email": "organization_name",
        }))
        assert response.status_code == 400
    asyncio.run(run())


def test_rejection_persists_without_silent_remapping():
    async def run():
        install_context()
        response = await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={"company": None}))
        assert response["confirmed_mapping"]["company"]["status"] == "rejected"
        current = await backend_server.get_schema_mapping()
        assert current["mapping"]["company"]["status"] == "rejected"
        assert current["mapping"]["company"]["source_column"] is None
    asyncio.run(run())


def test_confirmed_mapping_persists_for_active_analysis_context():
    async def run():
        install_context()
        await backend_server.confirm_schema_mapping(backend_server.SchemaConfirmRequest(mapping={"company": "organization_name"}))
        first = await backend_server.get_schema_mapping()
        assert first["mapping"]["company"]["status"] == "confirmed"
        assert first["mapping"]["company"]["source_column"] == "organization_name"
    asyncio.run(run())


def test_empty_and_unknown_contexts_are_safe():
    async def run():
        install_context(pd.DataFrame())
        empty = await backend_server.get_schema_mapping()
        assert empty["mapping"]["company"]["status"] == "unmapped"
        install_context(pd.DataFrame({"notes": ["one", "two"]}))
        unknown = await backend_server.get_schema_mapping()
        assert unknown["mapping"]["company"]["status"] == "unmapped"
    asyncio.run(run())


def test_confirmed_mapping_is_json_serializable():
    install_context()
    mapping = confirmed_mapping({"company": "organization_name"}, profile_dataframe(backend_server.GLOBAL_DF))
    json.dumps(mapping)


def test_analyze_response_remains_compatible_and_adds_mapping():
    async def run():
        class Upload:
            filename = "mapping.csv"

            async def read(self):
                return b"organization_name,contact_email,mobile_number\nAcme,a@acme.com,5551234567\n"

        response = await backend_server.analyze(Upload())
        for field in (
            "issues", "duplicates", "suggestions", "metrics", "quality_score",
            "completeness_score", "validity_score", "uniqueness_score",
            "consistency_score", "risk_summary", "validation_summary", "sample_data", "profile",
        ):
            assert field in response
        assert response["schema_mapping"]["company"]["source_column"] == "organization_name"
    asyncio.run(run())
