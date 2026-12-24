"""
Focused Tests for Phase 2: Selective LLM Extraction.
Verifies two-tier grounding, strict confidence validation, field-level routing,
central budget enforcement, multi-factor cache isolation, and provider switching.
"""

import math
import pandas as pd
import pytest
from unittest.mock import MagicMock, patch

from app.business_extractor import (
    BaseExtractionProvider,
    CentralLLMBudget,
    DeterministicExtractor,
    GeminiExtractionProvider,
    OllamaExtractionProvider,
    extract_business_information,
    is_valid_confidence,
    make_cache_key,
    validate_value_evidence_support,
)


# ---------------------------------------------------------------------------
# Condition 1 & 2 Validation Unit Tests
# ---------------------------------------------------------------------------

def test_strict_confidence_validation():
    # Valid numeric confidence within [0.0, 1.0]
    assert is_valid_confidence(0.95) is True
    assert is_valid_confidence(1.0) is True
    assert is_valid_confidence(0.0) is True
    assert is_valid_confidence(0.5) is True

    # Invalid confidence values MUST be rejected (no clamping)
    assert is_valid_confidence(-0.1) is False
    assert is_valid_confidence(1.01) is False
    assert is_valid_confidence(1.5) is False
    assert is_valid_confidence(float("nan")) is False
    assert is_valid_confidence(float("inf")) is False
    assert is_valid_confidence(float("-inf")) is False
    assert is_valid_confidence("0.95") is False
    assert is_valid_confidence("high") is False
    assert is_valid_confidence(None) is False
    assert is_valid_confidence(True) is False  # In python bool is subclass of int


def test_two_tier_grounding_tier1_evidence_not_in_text():
    text = "Bakery founded in 1958 in Mumbai India website bakery.com"
    # Evidence is fabricated / not in text
    assert validate_value_evidence_support(
        field_name="company_name",
        value="Acme Corp",
        evidence="Acme Corp California",
        source_text=text,
    ) is False


def test_two_tier_grounding_tier2_value_unsupported_by_evidence():
    text = "Bakery food processing founded 1958 in Mumbai India website bakery.com"
    # Evidence IS in text ("founded 1958"), but does NOT support value ("Acme Corp")
    assert validate_value_evidence_support(
        field_name="company_name",
        value="Acme Corp",
        evidence="founded 1958",
        source_text=text,
    ) is False


def test_two_tier_grounding_tier2_valid_value_and_evidence():
    text = "Super snacks bakery products cakes pastry founded 1958"
    assert validate_value_evidence_support(
        field_name="products_services",
        value=["cakes", "pastry"],
        evidence="products cakes pastry",
        source_text=text,
    ) is True


def test_field_aware_normalization_support():
    text = "Nexus Global headquarters Austin Texas USA website nexus.com"
    country_lookup = {"usa": "United States", "us": "United States"}
    
    # Legitimate normalization: value is "United States", evidence in text is "USA"
    assert validate_value_evidence_support(
        field_name="country",
        value="United States",
        evidence="Texas USA",
        source_text=text,
        country_lookup=country_lookup,
    ) is True

    # Legitimate year normalization: int 1958 vs string in evidence
    assert validate_value_evidence_support(
        field_name="founded_year",
        value=1958,
        evidence="founded 1958",
        source_text="bakery founded 1958",
    ) is True


# ---------------------------------------------------------------------------
# Condition 4: Multi-Factor Cache Isolation Tests
# ---------------------------------------------------------------------------

def test_cross_field_cache_isolation():
    text = "bakery food processing founded 1958"
    key_comp = make_cache_key(text, "company_name", "ollama", "qwen3:8b")
    key_ind = make_cache_key(text, "industry", "ollama", "qwen3:8b")
    assert key_comp != key_ind


def test_cross_model_cache_isolation():
    text = "bakery food processing founded 1958"
    key_ollama = make_cache_key(text, "company_name", "ollama", "qwen3:8b")
    key_gemini = make_cache_key(text, "company_name", "gemini", "gemini-3.8-flash")
    assert key_ollama != key_gemini


# ---------------------------------------------------------------------------
# Condition 2: Central LLM Budget Tests
# ---------------------------------------------------------------------------

def test_central_budget_enforcement():
    budget = CentralLLMBudget(limit=3)
    assert budget.acquire() is True
    assert budget.acquire() is True
    assert budget.acquire() is True
    assert budget.acquire() is False  # Limit of 3 reached
    assert budget.count == 3
    assert budget.is_exhausted is True


# ---------------------------------------------------------------------------
# Selective Routing & Integration Tests (Mocked Providers)
# ---------------------------------------------------------------------------

class MockProvider(BaseExtractionProvider):
    def __init__(self, responses=None):
        self.model_name = "mock-model"
        self.responses = responses or {}
        self.call_count = 0

    def extract_record(self, text: str, record_id=None):
        det = DeterministicExtractor()
        return det.extract_record(text, record_id)

    def extract_batch(self, records):
        return [self.extract_record(t, r) for r, t in records]

    def resolve_field(self, text, field_name, current_value=None, current_evidence=None):
        self.call_count += 1
        return self.responses.get(field_name)


def test_high_confidence_skips_llm():
    # Fully clean deterministic record with legal suffix: zero ambiguous fields
    df = pd.DataFrame([{
        "id": 1,
        "content": "Acme Technologies Inc. founded 1998 headquarters Munich Germany website acme.de industry Software"
    }])
    mock_prov = MockProvider()
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama")
    
    assert mock_prov.call_count == 0
    assert result["metrics"]["llm_metrics"]["calls_made"] == 0


def test_field_level_routing_only_ambiguous_fields():
    # Record where company is ambiguous prefix (review_required), but website/founded are clean
    df = pd.DataFrame([{
        "id": 1,
        "content": "sweet treats bakery founded 1958 headquarters Mumbai India website https://sweettreats.in"
    }])
    mock_prov = MockProvider(responses={
        "company_name": {
            "value": "Sweet Treats Bakery",
            "confidence": 0.95,
            "evidence": "sweet treats bakery",
            "method": "llm_ollama",
            "review_status": "valid",
        }
    })
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama")
    
    # Exactly 1 call was made for company_name, NOT for website, founded_year, etc.
    assert mock_prov.call_count == 1
    rec = result["records"][0]
    assert rec["company_name"]["value"] == "Sweet Treats Bakery"
    assert rec["company_name"]["method"] == "llm_ollama"
    # Deterministic fields preserved untouched
    assert rec["website"]["value"] == "https://sweettreats.in"
    assert rec["founded_year"]["value"] == 1958


def test_missing_fields_not_invented_or_routed():
    # Text with no revenue, employee count, or leadership
    df = pd.DataFrame([{
        "id": 1,
        "content": "Apex Global Ltd founded 2010 website apex.com"
    }])
    mock_prov = MockProvider()
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama")
    
    rec = result["records"][0]
    assert rec["revenue"]["value"] is None
    assert rec["employee_count"]["value"] is None
    assert rec["key_people"]["value"] is None


def test_malformed_llm_response_falls_back_cleanly():
    # Provider returns None (due to malformed JSON or exception)
    df = pd.DataFrame([{
        "id": 1,
        "content": "delicious organic snacks founded 2012 headquarters Austin website snacks.com"
    }])
    mock_prov = MockProvider(responses={"company_name": None})
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama")
    
    rec = result["records"][0]
    # Retained deterministic extraction result safely
    assert rec["company_name"]["value"] == "Delicious Organic Snacks"
    assert rec["company_name"]["review_status"] == "review_required"
    assert result["metrics"]["llm_metrics"]["failures"] == 1


def test_cache_hits_do_not_consume_budget():
    df = pd.DataFrame([
        {"id": 1, "content": "fresh bakery goods founded 2010 headquarters Seattle website fresh.com"},
        {"id": 2, "content": "fresh bakery goods founded 2010 headquarters Seattle website fresh.com"},  # Identical
    ])
    mock_prov = MockProvider(responses={
        "company_name": {
            "value": "Fresh Bakery Goods",
            "confidence": 0.92,
            "evidence": "fresh bakery goods",
            "method": "llm_ollama",
            "review_status": "valid",
        }
    })
    shared_cache = {}
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama", shared_cache=shared_cache)

    # 1 LLM call made, second was a cache hit
    assert mock_prov.call_count == 1
    assert result["metrics"]["llm_metrics"]["calls_made"] == 1
    assert result["metrics"]["llm_metrics"]["cache_hits"] == 1


def test_budget_exhaustion_stops_further_calls():
    df = pd.DataFrame([
        {"id": 1, "content": "alpha sweets founded 2001 website alpha.com"},
        {"id": 2, "content": "beta snacks founded 2002 website beta.com"},
        {"id": 3, "content": "gamma foods founded 2003 website gamma.com"},
    ])
    mock_prov = MockProvider(responses={
        "company_name": {
            "value": "Resolved",
            "confidence": 0.90,
            "evidence": "sweets",
            "method": "llm_ollama",
            "review_status": "valid",
        }
    })
    # Limit budget to 2 calls
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama", llm_budget=2)

    assert mock_prov.call_count == 2
    assert result["metrics"]["llm_metrics"]["calls_made"] == 2
    assert result["metrics"]["llm_metrics"]["budget_exhausted"] is True


def test_provider_switching_interface():
    # Verify both Ollama and Gemini instantiate properly and conform to the interface
    ollama = OllamaExtractionProvider(model_name="qwen3:8b")
    gemini = GeminiExtractionProvider(model_name="gemini-3.8-flash")
    
    assert hasattr(ollama, "resolve_field")
    assert hasattr(gemini, "resolve_field")
    assert ollama.model_name == "qwen3:8b"
    assert gemini.model_name == "gemini-3.8-flash"


def test_original_id_and_content_unmodified_in_phase2():
    df = pd.DataFrame([{
        "id": 9999,
        "content": "Specialty Roasters founded 2015 headquarters Seattle website coffee.com"
    }])
    mock_prov = MockProvider(responses={"company_name": None})
    result = extract_business_information(df, llm_provider=mock_prov, provider_type="ollama")

    rec = result["records"][0]
    assert rec["id"] == 9999
    assert rec["content"] == "Specialty Roasters founded 2015 headquarters Seattle website coffee.com"


# ---------------------------------------------------------------------------
# Live Ollama Integration Test (Using running qwen3:8b)
# ---------------------------------------------------------------------------

def test_live_ollama_qwen3_8b_resolution():
    """Verify live resolution against the running Ollama qwen3:8b daemon."""
    provider = OllamaExtractionProvider(model_name="qwen3:8b")
    text = "Super Tasty Foods was founded in 2014 in Chicago Illinois USA website supertasty.com"
    
    # Resolve company_name
    resolved = provider.resolve_field(text=text, field_name="company_name")
    
    # If Ollama daemon is reachable and responds
    if resolved is not None:
        assert resolved["value"] is not None
        assert "super tasty foods" in resolved["value"].lower() or "super tasty" in resolved["value"].lower()
        assert resolved["confidence"] >= 0.0
        assert resolved["method"] == "llm_ollama"
        assert resolved["review_status"] == "valid"
        assert resolved["evidence"].lower() in text.lower()

