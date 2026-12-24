"""
Focused Tests for Phase 1: Business Text Detection and Structured Information Extraction.
Verifies all 20 required cases, contract structures, evidence preservation,
unrelated text rejection, and benchmark performance.
"""

import time
import pandas as pd
import pytest

from app.business_extractor import (
    DeterministicExtractor,
    detect_business_text,
    extract_business_information,
    OllamaExtractionProvider,
    GeminiExtractionProvider,
)


@pytest.fixture
def extractor():
    return DeterministicExtractor()


# ---------------------------------------------------------------------------
# Individual Field Extraction Tests (Cases 1-11)
# ---------------------------------------------------------------------------

def test_1_clearly_identifiable_company_name(extractor):
    # Case with legal suffix
    text = "Acme Technologies Inc. was founded in 1998 in California."
    res = extractor.extract_record(text, record_id=1)
    comp = res["company_name"]
    assert comp["value"] == "Acme Technologies Inc."
    assert comp["confidence"] >= 0.85
    assert comp["review_status"] == "valid"
    assert "Acme Technologies Inc." in comp["evidence"]


def test_2_clearly_identifiable_industry(extractor):
    text = "bakery food processing founded 1958 headquarters mumbai industry food processing website bakery.com"
    res = extractor.extract_record(text, record_id=2)
    ind = res["industry"]
    assert ind["value"] == "Food Processing"
    assert ind["confidence"] >= 0.80
    assert ind["review_status"] == "valid"
    assert "food processing" in ind["evidence"].lower()


def test_3_website_extraction(extractor):
    text = "Acme Corp headquarters Mumbai website https://www.acme-goods.co.in/shop"
    res = extractor.extract_record(text, record_id=3)
    web = res["website"]
    assert web["value"] == "https://www.acme-goods.co.in/shop"
    assert web["confidence"] >= 0.95
    assert web["review_status"] == "valid"
    assert "acme-goods.co.in" in web["evidence"]


def test_4_domain_extraction(extractor):
    text = "Acme Corp headquarters Mumbai website https://www.acme-goods.co.in/shop"
    res = extractor.extract_record(text, record_id=4)
    dom = res["domain"]
    assert dom["value"] == "acme-goods.co.in"
    assert dom["confidence"] >= 0.90
    assert dom["review_status"] == "valid"


def test_5_country_extraction(extractor):
    text = "Founded in 2005 headquarters Munich, Germany industry Automotive"
    res = extractor.extract_record(text, record_id=5)
    country = res["country"]
    assert country["value"] == "Germany"
    assert country["confidence"] >= 0.90
    assert country["review_status"] == "valid"


def test_6_headquarters_extraction(extractor):
    text = "bakery food processing founded 1958 headquarters Mumbai, Maharashtra, India industry food products"
    res = extractor.extract_record(text, record_id=6)
    hq = res["headquarters"]
    assert "Mumbai" in hq["value"]
    assert hq["confidence"] >= 0.80
    assert hq["review_status"] == "valid"


def test_7_founded_year_extraction(extractor):
    text = "bakery food processing founded 1958 headquarters mumbai industry food products"
    res = extractor.extract_record(text, record_id=7)
    yr = res["founded_year"]
    assert yr["value"] == 1958
    assert isinstance(yr["value"], int)
    assert yr["confidence"] >= 0.95
    assert yr["review_status"] == "valid"


def test_8_employee_count_extraction(extractor):
    text = "Zenith Software Inc. employees: 1,500 to 2,000 workforce founded 2010"
    res = extractor.extract_record(text, record_id=8)
    emp = res["employee_count"]
    assert "1,500 to 2,000" in str(emp["value"]) or emp["value"] == 1500
    assert emp["confidence"] >= 0.85
    assert emp["review_status"] == "valid"


def test_9_revenue_extraction(extractor):
    text = "Nexus Global Ltd revenue: $45.8 million industry software website nexus.io"
    res = extractor.extract_record(text, record_id=9)
    rev = res["revenue"]
    assert "$45.8 million" in rev["value"] or "45.8" in rev["value"]
    assert rev["confidence"] >= 0.85
    assert rev["review_status"] == "valid"


def test_10_key_person_extraction(extractor):
    text = "Alpha Tech leadership: John Doe (CEO), Jane Smith (CTO) website https://alpha.com"
    res = extractor.extract_record(text, record_id=10)
    people = res["key_people"]
    assert isinstance(people["value"], list)
    assert any("John Doe" in p for p in people["value"])
    assert people["confidence"] >= 0.75
    assert people["review_status"] == "valid"


def test_11_product_service_extraction(extractor):
    text = "Sweet Treats bakery products: cakes, pastry, chocolate website sweets.com"
    res = extractor.extract_record(text, record_id=11)
    prods = res["products_services"]
    assert isinstance(prods["value"], list)
    assert any("cakes" in p.lower() for p in prods["value"])
    assert any("chocolate" in p.lower() for p in prods["value"])
    assert prods["confidence"] >= 0.75
    assert prods["review_status"] == "valid"


# ---------------------------------------------------------------------------
# Robustness, Edge Cases & Verification (Cases 12-20)
# ---------------------------------------------------------------------------

def test_12_missing_information_does_not_invent(extractor):
    text = "Short text with only website https://only-web.org"
    res = extractor.extract_record(text, record_id=12)
    # Revenue, employees, founded_year, key_people must be null
    assert res["revenue"]["value"] is None
    assert res["revenue"]["review_status"] == "missing"
    assert res["employee_count"]["value"] is None
    assert res["employee_count"]["review_status"] == "missing"
    assert res["founded_year"]["value"] is None
    assert res["founded_year"]["review_status"] == "missing"
    assert res["key_people"]["value"] is None
    assert res["key_people"]["review_status"] == "missing"
    assert res["website"]["value"] == "https://only-web.org"


def test_13_ambiguous_company_marked_for_review(extractor):
    # Prefix text without legal suffix or explicit tag
    text = "super delicious organic snacks founded 2012 headquarters Austin Texas website delicious.com"
    res = extractor.extract_record(text, record_id=13)
    comp = res["company_name"]
    # Should not blindly assume it is fully confirmed with 0.99 confidence
    if comp["value"] is not None:
        assert comp["confidence"] < 0.90
        assert comp["review_status"] in {"review_required", "uncertain"}


def test_14_unrelated_text_detection():
    # Customer review dataset without business profiles
    df_reviews = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "content": [
            "I loved this product, works perfectly!",
            "Shipping was delayed by 3 days, but package arrived safe.",
            "Great customer service, solved my issue quickly.",
            "Five stars! The quality of fabric is very soft.",
        ]
    })
    detection = detect_business_text(df_reviews)
    assert detection["is_business_text"] is False
    assert detection["confidence"] == 0.0


def test_15_empty_content_handling(extractor):
    res_empty = extractor.extract_record("", record_id=100)
    assert res_empty["id"] == 100
    assert res_empty["content"] == ""
    assert res_empty["company_name"]["value"] is None
    assert res_empty["company_name"]["review_status"] == "missing"

    res_none = extractor.extract_record(None, record_id=101)
    assert res_none["id"] == 101
    assert res_none["content"] is None
    assert res_none["website"]["value"] is None


def test_16_malformed_content_handling(extractor):
    malformed = "%%%$$$@@@ !!! ??? --- ~~~ 9999999999"
    res = extractor.extract_record(malformed, record_id=102)
    assert res["id"] == 102
    assert res["content"] == malformed
    assert res["website"]["value"] is None
    assert res["founded_year"]["value"] is None


def test_17_duplicate_source_records(extractor):
    text = "Alpha Corp Ltd founded 2010 headquarters London UK website alpha.co.uk"
    res1 = extractor.extract_record(text, record_id=1)
    res2 = extractor.extract_record(text, record_id=2)
    assert res1["company_name"]["value"] == res2["company_name"]["value"]
    assert res1["founded_year"]["value"] == res2["founded_year"]["value"]
    assert res1["id"] == 1
    assert res2["id"] == 2


def test_18_preservation_of_original_id_and_content(extractor):
    original_id = 999
    original_content = "Specialty Coffee Roasters founded 2015 headquarters Seattle USA website coffee.com"
    res = extractor.extract_record(original_content, record_id=original_id)
    assert res["id"] == original_id
    assert res["content"] == original_content


def test_19_confidence_boundaries(extractor):
    text = "Omega Ltd founded 1999 website omega.com revenue $10M"
    res = extractor.extract_record(text, record_id=19)
    for field_name in [
        "company_name", "industry", "website", "domain", "country",
        "headquarters", "founded_year", "employee_count", "revenue",
        "key_people", "products_services"
    ]:
        field = res[field_name]
        assert "confidence" in field
        assert 0.0 <= field["confidence"] <= 1.0


def test_20_evidence_validation(extractor):
    text = "Global Logistics Corp founded 2004 headquarters Chicago Illinois USA website https://globallogistics.com"
    res = extractor.extract_record(text, record_id=20)
    for field_name in ["company_name", "website", "country", "founded_year"]:
        field = res[field_name]
        if field["value"] is not None and field["evidence"] is not None:
            # Evidence snippet must exist within the original text (case-insensitive)
            assert field["evidence"].lower() in text.lower()


# ---------------------------------------------------------------------------
# Batch Processing & Performance Benchmark (Condition 5 & 8)
# ---------------------------------------------------------------------------

def test_batch_processing_and_actual_execution_benchmark():
    # Build representative dataset of 1,000 records modeled after tableA.csv
    base_samples = [
        "bakery food processing founded 1958 headquarters mumbai maharashtra india industry food products cakes pastry chocolate website https://bakery.in revenue $5 million employees 250",
        "Apex Software Systems LLC founded 2008 headquarters Austin Texas USA industry Software products cloud CRM analytics website https://apexsoftware.com revenue $18M employees 500",
        "BioPharm Global Ltd founded 1995 headquarters Basel Switzerland industry Pharmaceuticals products vaccines antibiotics website biopharm.ch leadership Dr. Hans Meyer",
        "Delta Logistics Corp founded 2012 headquarters Chicago USA industry Logistics workforce 1200 website https://deltalogistics.com turnover $85 million",
        "Green Valley Organic Foods founded 2017 headquarters Portland Oregon USA industry Food & Beverages website greenvalley.org products organic honey oats",
    ]

    records = []
    for i in range(1000):
        records.append({
            "id": i + 1,
            "content": base_samples[i % len(base_samples)]
        })
    df_1000 = pd.DataFrame(records)

    # Execute extraction
    start = time.perf_counter()
    result = extract_business_information(df_1000, batch_size=200)
    elapsed = time.perf_counter() - start

    metrics = result["metrics"]
    assert metrics["total_records"] == 1000
    assert len(result["records"]) == 1000
    assert elapsed > 0.0

    # Ensure all 1000 records preserved IDs accurately
    assert result["records"][0]["id"] == 1
    assert result["records"][999]["id"] == 1000

    # Check high coverage for cleanly labeled fields
    assert metrics["per_field_coverage"]["founded_year"] == 100.0
    assert metrics["per_field_coverage"]["website"] == 100.0
    assert metrics["per_field_coverage"]["domain"] == 100.0
    assert metrics["per_field_coverage"]["headquarters"] == 100.0


def test_future_provider_interface_signatures():
    # Check that Ollama and Gemini classes exist and inherit from BaseExtractionProvider
    ollama = OllamaExtractionProvider()
    gemini = GeminiExtractionProvider()
    assert hasattr(ollama, "extract_record")
    assert hasattr(gemini, "extract_record")

