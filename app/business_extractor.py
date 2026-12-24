"""
Business Text Detection and Structured Information Extraction Module.
Phase 1: Deterministic detection and extraction with extensible LLM provider interfaces.
"""

from abc import ABC, abstractmethod
import hashlib
import json
import logging
import math
import re
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import unicodedata
import pandas as pd
import requests

logger = logging.getLogger("business_extractor")

# Reuse existing utilities safely from app.validator and app.data_profiler
try:
    from app.validator import KNOWN_COUNTRIES, COUNTRY_ALIASES, LEGAL_SUFFIXES, DOMAIN_REGEX
except ImportError:
    KNOWN_COUNTRIES = {"united states", "india", "germany", "france", "canada", "united kingdom", "australia"}
    COUNTRY_ALIASES = {"usa": "United States", "uk": "United Kingdom"}
    LEGAL_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "corp", "corporation", "co", "company"}
    DOMAIN_REGEX = re.compile(r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$')

try:
    from app.ai_cleaner import call_gemini
except ImportError:
    call_gemini = None

# ---------------------------------------------------------------------------
# Business Indicators & Taxonomies
# ---------------------------------------------------------------------------

CANDIDATE_TEXT_COLUMNS = {
    "content",
    "description",
    "company_description",
    "business_information",
    "profile",
    "about",
    "business_profile",
    "company_profile",
    "summary",
    "text",
}

BUSINESS_INDICATOR_KEYWORDS = {
    "founded", "headquarters", "industry", "website", "products", "services",
    "revenue", "employees", "workforce", "leadership", "ceo", "founder",
    "incorporated", "established", "turnover", "subsidiary", "offerings",
}

STANDARD_INDUSTRIES = [
    "food processing", "food products", "food & beverages", "software",
    "information technology", "technology", "manufacturing", "automotive",
    "healthcare", "pharmaceuticals", "finance", "financial services", "banking",
    "retail", "e-commerce", "telecommunications", "construction", "real estate",
    "education", "hospitality", "transportation", "logistics", "aerospace",
    "biotechnology", "chemicals", "consumer goods", "energy", "oil & gas",
    "entertainment", "media", "insurance", "mining", "professional services",
    "agriculture", "apparel", "textiles", "consulting",
]

# Pre-compiled high-performance regular expressions
RE_EXPLICIT_WEBSITE = re.compile(
    r'\b(?:website|site|url|web)\s*[:\-]?\s*([a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s,;"\'<>]*)?)',
    re.IGNORECASE,
)
RE_URL = re.compile(
    r'\b(?:https?://|www\.)[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s,;"\'<>]*)?'
    r'|\b[a-z0-9.-]+\.[a-z]{2,6}(?:/[^\s,;"\'<>]*)?',
    re.IGNORECASE,
)
RE_FOUNDED = re.compile(
    r'\b(?:founded|established|est\.?|incorporated|started|inception)'
    r'\s*(?:in|year|date)?\s*[:\-]?\s*(1[789]\d{2}|20[0-2]\d)\b'
    r'|\b(1[789]\d{2}|20[0-2]\d)\s*(?:founded|established)\b',
    re.IGNORECASE,
)
RE_REVENUE = re.compile(
    r'\b(?:revenue|sales|turnover|annual revenue)'
    r'\s*(?:of|is|:)?\s*([$€£₹¥]?\s*\d+(?:\.\d+)?\s*(?:billion|million|thousand|bn|m|k|crore|lakh|usd|eur|gbp|inr)?(?:\s*usd|\s*eur|\s*inr)?)\b'
    r'|\b([$€£₹¥]\s*\d+(?:\.\d+)?\s*(?:billion|million|thousand|bn|m|k|crore|lakh)?)\b',
    re.IGNORECASE,
)
RE_EMPLOYEES = re.compile(
    r'\b(?:employee[s]?|workforce|staff|headcount|team size)'
    r'\s*(?:count|size)?\s*(?:of|is|:)?\s*([0-9,]+(?:\s*(?:to|-)\s*[0-9,]+)?\s*(?:\+)?|\b(?:1-10|11-50|51-200|201-500|501-1000|1001-5000|5001-10000|10000\+)\b)'
    r'|\b([0-9,]+\+?)\s*(?:employees|staff|workers)\b',
    re.IGNORECASE,
)
RE_HEADQUARTERS = re.compile(
    r'\b(?:headquarters|headquarter|hq|based in|located in|location)\s*[:\-]?\s*'
    r'([a-zA-Z0-9\s,.-]+?)(?=\s+(?:industry|founded|established|country|website|revenue|employees|products|services|key people|ceo|leadership)|$)',
    re.IGNORECASE,
)
RE_INDUSTRY = re.compile(
    r'\b(?:industry|sector|business sector|domain)\s*[:\-]?\s*'
    r'([a-zA-Z0-9\s&/,-]+?)(?=\s+(?:products|services|offerings|headquarters|founded|website|revenue|employees|key people|leadership)|$)',
    re.IGNORECASE,
)
RE_PRODUCTS = re.compile(
    r'\b(?:products|services|offerings|specialties|product line)\s*[:\-]?\s*'
    r'([a-zA-Z0-9\s&/,-]+?)(?=\s+(?:website|revenue|employees|headquarters|industry|founded|key people|leadership|url)|$)',
    re.IGNORECASE,
)
RE_KEY_PEOPLE = re.compile(
    r'\b(?:key people|leadership|founders?|ceo|executives?|directors?)\s*[:\-]?\s*'
    r'([a-zA-Z0-9\s&/,\(\)\.-]+?)(?=\s+(?:website|revenue|employees|headquarters|industry|founded|products|services|url)|$)',
    re.IGNORECASE,
)
RE_COMPANY_PREFIX = re.compile(
    r'^([a-zA-Z0-9\s&\'.-]+?)(?=\s+(?:founded|headquarters|hq|industry|products|website|is a|operates in|was established)|$)',
    re.IGNORECASE,
)
RE_EXPLICIT_COMPANY = re.compile(
    r'\b(?:company name|company|organization)\s*[:\-]?\s*([a-zA-Z0-9\s&\'.-]+?)(?=\s+(?:is|was|operates|industry|founded|headquarters|website)|$)',
    re.IGNORECASE,
)


def _extracted_field(
    value: Any = None,
    confidence: float = 0.0,
    evidence: Optional[str] = None,
    method: str = "deterministic_regex",
    review_status: str = "valid",
) -> Dict[str, Any]:
    """Uniform field structure honoring condition 4."""
    if value is None or value == "" or (isinstance(value, list) and len(value) == 0):
        return {
            "value": None,
            "confidence": 0.0,
            "evidence": None,
            "method": method,
            "review_status": "missing",
        }
    
    # If confidence is below 0.70, force review_status to review_required
    if confidence < 0.70 and review_status == "valid":
        review_status = "review_required"

    return {
        "value": value,
        "confidence": round(float(confidence), 4),
        "evidence": str(evidence).strip() if evidence else None,
        "method": method,
        "review_status": review_status,
    }


def is_valid_confidence(confidence: Any) -> bool:
    """Strict confidence validation: rejects non-numeric, bool, NaN, inf, < 0.0 or > 1.0."""
    if isinstance(confidence, bool):
        return False
    if not isinstance(confidence, (int, float)):
        return False
    if math.isnan(confidence) or math.isinf(confidence):
        return False
    if confidence < 0.0 or confidence > 1.0:
        return False
    return True


def validate_value_evidence_support(
    field_name: str,
    value: Any,
    evidence: Any,
    source_text: str,
    country_lookup: Optional[Dict[str, str]] = None,
) -> bool:
    """
    Two-tier field-aware evidence & value validation (Condition 1 & 4).
    Tier 1: evidence must be a verbatim substring in source_text.
    Tier 2: field-aware check that evidence actually substantiates the value (allowing legitimate normalization).
    """
    if not evidence or not isinstance(evidence, str) or not evidence.strip():
        return False

    ev_clean = evidence.strip()
    ev_lower = ev_clean.lower()
    src_lower = source_text.lower()

    # Tier 1: Evidence must be a verbatim substring in source_text
    if ev_lower not in src_lower:
        return False

    if value is None:
        return False

    # Tier 2: Field-aware validation rules
    if field_name == "founded_year":
        # Supports integer or numeric string
        year_str = str(value).strip()
        return bool(re.search(r'\b' + re.escape(year_str) + r'\b', ev_clean))

    if field_name == "country":
        val_lower = str(value).strip().lower()
        if val_lower in ev_lower:
            return True
        # Legitimate normalization: e.g. evidence "USA" / "US" -> value "United States"
        if country_lookup:
            tokens = re.split(r'[\s,.-]+', ev_lower)
            for t in tokens:
                canonical = country_lookup.get(t, "").lower()
                if canonical == val_lower:
                    return True
        return False

    if field_name in {"website", "domain"}:
        val_clean = str(value).strip().lower()
        val_clean = re.sub(r'^https?://', '', val_clean).strip('/')
        val_clean = re.sub(r'^www\.', '', val_clean)
        core_domain = val_clean.split('/')[0].split('?')[0]
        return core_domain in ev_lower

    if field_name == "employee_count":
        digits = re.findall(r'\d+', str(value))
        if not digits:
            return False
        return any(d in ev_clean for d in digits)

    if field_name == "revenue":
        digits = re.findall(r'\d+', str(value))
        if not digits:
            return False
        return any(d in ev_clean for d in digits)

    if field_name in {"products_services", "key_people"}:
        if isinstance(value, list):
            # At least one extracted item has key tokens in evidence
            for item in value:
                item_tokens = [tok for tok in str(item).lower().split() if len(tok) > 2]
                if item_tokens and any(tok in ev_lower for tok in item_tokens):
                    return True
                elif not item_tokens and str(item).lower() in ev_lower:
                    return True
            return False
        else:
            val_tokens = [tok for tok in str(value).lower().split() if len(tok) > 2]
            return any(tok in ev_lower for tok in val_tokens) if val_tokens else str(value).lower() in ev_lower

    # For company_name, industry, headquarters:
    val_str = str(value).strip().lower()
    if val_str in ev_lower:
        return True

    # Token overlap check (accounting for casing or minor formatting)
    val_tokens = [t for t in re.split(r'[\s,.-]+', val_str) if len(t) > 2]
    if val_tokens:
        overlap = sum(1 for t in val_tokens if t in ev_lower)
        return (overlap / len(val_tokens)) >= 0.5

    return False


def make_cache_key(
    text: str,
    field_name: str,
    provider: str,
    model: str,
    schema_version: str = "v2",
) -> str:
    """Multi-factor cache key ensuring cross-field, cross-provider, cross-model isolation (Condition 4)."""
    normalized_text = re.sub(r'\s+', ' ', text.strip().lower())
    digest_input = f"{normalized_text}|{field_name.lower()}|{provider.lower()}|{model.lower()}|{schema_version}"
    return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()


class CentralLLMBudget:
    """Thread-safe central budget enforcement across entire extraction run (Condition 2)."""

    def __init__(self, limit: int = 25):
        self.limit = limit
        self._count = 0
        self._lock = threading.Lock()

    def acquire(self) -> bool:
        with self._lock:
            if self._count < self.limit:
                self._count += 1
                return True
            return False

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    @property
    def is_exhausted(self) -> bool:
        with self._lock:
            return self._count >= self.limit

    def reset(self):
        with self._lock:
            self._count = 0


# ---------------------------------------------------------------------------
# Stage 2: Business Text Detection
# ---------------------------------------------------------------------------

def detect_business_text(
    df: pd.DataFrame,
    sample_size: int = 100,
) -> Dict[str, Any]:
    """
    Detect whether a dataset contains unstructured business text in any column.
    
    Inspects a bounded sample of records, checks for keyword/indicator co-occurrence,
    and returns detection status, confidence, and evidence.
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return {
            "is_business_text": False,
            "detected_column": None,
            "confidence": 0.0,
            "evidence": [],
            "sample_size_inspected": 0,
            "indicator_counts": {},
        }

    # Identify candidate columns: name match prioritized, or any non-numeric string column
    target_col = None
    for col in df.columns:
        if str(col).lower().strip() in CANDIDATE_TEXT_COLUMNS:
            target_col = col
            break
            
    if target_col is None:
        # Check text columns with longest average length
        for col in df.columns:
            series = df[col].dropna()
            if not series.empty and series.dtype == "object":
                sample_lens = series.head(20).astype(str).str.len()
                if sample_lens.mean() > 40:
                    target_col = col
                    break

    if target_col is None:
        return {
            "is_business_text": False,
            "detected_column": None,
            "confidence": 0.0,
            "evidence": [],
            "sample_size_inspected": 0,
            "indicator_counts": {},
        }

    # Inspect bounded sample
    sample_series = df[target_col].dropna().astype(str).head(sample_size)
    if sample_series.empty:
        return {
            "is_business_text": False,
            "detected_column": target_col,
            "confidence": 0.0,
            "evidence": [],
            "sample_size_inspected": 0,
            "indicator_counts": {},
        }

    total_inspected = len(sample_series)
    indicator_counts = {kw: 0 for kw in BUSINESS_INDICATOR_KEYWORDS}
    sample_evidence = []
    business_row_count = 0

    for text in sample_series:
        lower_text = text.lower()
        matched_indicators = [kw for kw in BUSINESS_INDICATOR_KEYWORDS if re.search(r'\b' + re.escape(kw) + r'\b', lower_text)]
        for kw in matched_indicators:
            indicator_counts[kw] += 1

        # Check regex signals
        has_url = bool(RE_URL.search(text))
        has_year = bool(RE_FOUNDED.search(text))
        has_hq = bool(RE_HEADQUARTERS.search(text))
        has_rev = bool(RE_REVENUE.search(text))
        has_emp = bool(RE_EMPLOYEES.search(text))

        # A row is considered business-related if it has >= 2 business indicators or 1 explicit keyword + URL/Year
        signal_score = len(matched_indicators) + (1.5 if has_url else 0) + (1.5 if has_year else 0) + (1.0 if has_hq else 0)
        if signal_score >= 2.5:
            business_row_count += 1
            if len(sample_evidence) < 5:
                # Store sample snippet as evidence
                snippet = text[:120] + "..." if len(text) > 120 else text
                sample_evidence.append(snippet)

    business_ratio = business_row_count / total_inspected if total_inspected > 0 else 0.0
    
    # Require at least 25% of rows to match multiple co-occurring business indicators
    # to avoid false positives on random reviews with words like "website"
    is_business = business_ratio >= 0.25 and any(indicator_counts[k] > 0 for k in ["founded", "headquarters", "industry", "revenue", "employees"])
    confidence = min(0.99, max(0.0, business_ratio * 0.85 + (0.15 if business_ratio > 0.5 else 0.0))) if is_business else 0.0

    return {
        "is_business_text": bool(is_business),
        "detected_column": str(target_col) if is_business else None,
        "confidence": round(confidence, 4),
        "evidence": sample_evidence,
        "sample_size_inspected": total_inspected,
        "indicator_counts": {k: v for k, v in indicator_counts.items() if v > 0},
    }


# ---------------------------------------------------------------------------
# Base Provider Interface for Extractor
# ---------------------------------------------------------------------------

class BaseExtractionProvider(ABC):
    """Abstract interface supporting deterministic, Ollama, and Gemini extractors."""

    @abstractmethod
    def extract_record(self, text: str, record_id: Any = None) -> Dict[str, Any]:
        """Extract structured business fields from a single text record."""
        pass

    @abstractmethod
    def extract_batch(
        self,
        records: List[Tuple[Any, str]],
    ) -> List[Dict[str, Any]]:
        """Extract structured business fields from a batch of (id, text) tuples."""
        pass


# ---------------------------------------------------------------------------
# Deterministic Extraction Provider (Condition 1, 2, 3, 4, 5)
# ---------------------------------------------------------------------------

class DeterministicExtractor(BaseExtractionProvider):
    """High-speed, zero-cost deterministic extractor using compiled regex and rule boundaries."""

    def __init__(self):
        # Pre-process country mapping for fast matching
        self.country_lookup = {}
        for alias, canonical in COUNTRY_ALIASES.items():
            self.country_lookup[alias.lower()] = canonical
        for country in KNOWN_COUNTRIES:
            canonical = COUNTRY_ALIASES.get(country.lower(), country.title())
            self.country_lookup[country.lower()] = canonical

        # Pre-compile multi-word country regex once
        multi_words = [c for c in self.country_lookup.keys() if " " in c]
        if multi_words:
            self.multi_word_country_pattern = re.compile(
                r'\b(' + '|'.join(re.escape(c) for c in sorted(multi_words, key=len, reverse=True)) + r')\b',
                re.IGNORECASE,
            )
        else:
            self.multi_word_country_pattern = None

        # Pre-compile industry taxonomy regex once
        self.industry_taxonomy_pattern = re.compile(
            r'\b(' + '|'.join(re.escape(i) for i in sorted(STANDARD_INDUSTRIES, key=len, reverse=True)) + r')\b',
            re.IGNORECASE,
        )

        # Pre-process legal suffixes
        self.legal_suffixes = {s.lower() for s in LEGAL_SUFFIXES}

    def _extract_website_and_domain(self, text: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        match_exp = RE_EXPLICIT_WEBSITE.search(text)
        if match_exp:
            raw_url = match_exp.group(1).strip(".,;:'\"")
            evidence = match_exp.group(0)
        else:
            match = RE_URL.search(text)
            if not match:
                return _extracted_field(None), _extracted_field(None)
            raw_url = match.group(0).strip(".,;:'\"")
            evidence = match.group(0)

        # Standardize URL
        if not (raw_url.startswith("http://") or raw_url.startswith("https://")):
            url_value = f"https://{raw_url}"
        else:
            url_value = raw_url

        # Extract domain
        domain_part = re.sub(r'^https?://', '', url_value, flags=re.I)
        domain_part = re.sub(r'^www\.', '', domain_part, flags=re.I)
        domain_value = domain_part.split('/')[0].split('?')[0].lower().strip()

        website_field = _extracted_field(
            value=url_value,
            confidence=0.98,
            evidence=evidence,
            method="deterministic_regex",
            review_status="valid",
        )

        domain_field = _extracted_field(
            value=domain_value,
            confidence=0.95,
            evidence=evidence,
            method="deterministic_regex",
            review_status="valid",
        )
        return website_field, domain_field

    def _extract_founded_year(self, text: str) -> Dict[str, Any]:
        match = RE_FOUNDED.search(text)
        if not match:
            return _extracted_field(None)

        year_str = match.group(1) or match.group(2)
        try:
            year_int = int(year_str)
            # Sanity check year bounds
            if 1700 <= year_int <= 2026:
                return _extracted_field(
                    value=year_int,
                    confidence=0.96,
                    evidence=match.group(0),
                    method="deterministic_regex",
                    review_status="valid",
                )
        except (ValueError, TypeError):
            pass

        return _extracted_field(None)

    def _extract_country(self, text: str, hq_evidence: Optional[str] = None) -> Dict[str, Any]:
        # Priority 1: Check country tokens within headquarters segment
        search_target = hq_evidence if hq_evidence else text
        tokens = re.split(r'[\s,]+', search_target.strip())
        
        # Check from right to left (country usually ends a location string like "mumbai maharashtra india")
        for token in reversed(tokens):
            clean_tok = token.lower().strip(".,;:()")
            if clean_tok in self.country_lookup:
                canonical = self.country_lookup[clean_tok]
                return _extracted_field(
                    value=canonical,
                    confidence=0.92,
                    evidence=token,
                    method="dictionary_match",
                    review_status="valid",
                )

        # Check multi-word countries (e.g. "united states", "united kingdom")
        if self.multi_word_country_pattern:
            match_c = self.multi_word_country_pattern.search(search_target)
            if match_c:
                matched_key = match_c.group(1).lower()
                canonical = self.country_lookup.get(matched_key, matched_key.title())
                return _extracted_field(
                    value=canonical,
                    confidence=0.94,
                    evidence=match_c.group(0),
                    method="dictionary_match",
                    review_status="valid",
                )

        return _extracted_field(None)

    def _extract_headquarters(self, text: str) -> Tuple[Dict[str, Any], Optional[str]]:
        match = RE_HEADQUARTERS.search(text)
        if not match:
            return _extracted_field(None), None

        raw_hq = match.group(1).strip(" ,;:-")
        # Clean trailing labels or punctuation
        clean_hq = re.sub(r'^(?:is|was|at)\s+', '', raw_hq, flags=re.I).strip(" ,;:-")
        
        if not clean_hq or len(clean_hq) < 2:
            return _extracted_field(None), None

        field = _extracted_field(
            value=clean_hq,
            confidence=0.86,
            evidence=match.group(0),
            method="contextual_rule",
            review_status="valid",
        )
        return field, match.group(0)

    def _extract_employee_count(self, text: str) -> Dict[str, Any]:
        match = RE_EMPLOYEES.search(text)
        if not match:
            return _extracted_field(None)

        raw_emp = (match.group(1) or match.group(2)).strip(" ,;:-")
        # Standardize comma numbers
        norm_emp = raw_emp.replace(",", "").strip()
        
        # Check if integer or range
        val: Union[int, str]
        if norm_emp.isdigit():
            val = int(norm_emp)
        else:
            val = raw_emp

        return _extracted_field(
            value=val,
            confidence=0.90,
            evidence=match.group(0),
            method="deterministic_regex",
            review_status="valid",
        )

    def _extract_revenue(self, text: str) -> Dict[str, Any]:
        match = RE_REVENUE.search(text)
        if not match:
            return _extracted_field(None)

        rev_val = (match.group(1) or match.group(2)).strip(" ,;:-")
        return _extracted_field(
            value=rev_val,
            confidence=0.88,
            evidence=match.group(0),
            method="deterministic_regex",
            review_status="valid",
        )

    def _extract_industry(self, text: str) -> Dict[str, Any]:
        # 1. Explicit keyword match
        match = RE_INDUSTRY.search(text)
        if match:
            raw_ind = match.group(1).strip(" ,;:-")
            raw_ind = re.sub(r'^(?:is|in|of)\s+', '', raw_ind, flags=re.I).strip(" ,;:-")
            if raw_ind:
                return _extracted_field(
                    value=raw_ind.title(),
                    confidence=0.88,
                    evidence=match.group(0),
                    method="contextual_rule",
                    review_status="valid",
                )

        # 2. Taxonomy dictionary lookup
        match_tax = self.industry_taxonomy_pattern.search(text)
        if match_tax:
            return _extracted_field(
                value=match_tax.group(1).title(),
                confidence=0.82,
                evidence=match_tax.group(0),
                method="dictionary_match",
                review_status="valid",
            )

        return _extracted_field(None)

    def _extract_products_services(self, text: str) -> Dict[str, Any]:
        match = RE_PRODUCTS.search(text)
        if not match:
            return _extracted_field(None)

        raw_prods = match.group(1).strip(" ,;:-")
        raw_prods = re.sub(r'^(?:include|are|including)\s+', '', raw_prods, flags=re.I).strip(" ,;:-")
        
        # Split on commas or common listing separators
        items = [item.strip() for item in re.split(r'[,;]|\band\b', raw_prods) if item.strip()]
        if not items:
            items = [raw_prods]

        return _extracted_field(
            value=items,
            confidence=0.82,
            evidence=match.group(0),
            method="contextual_rule",
            review_status="valid",
        )

    def _extract_key_people(self, text: str) -> Dict[str, Any]:
        match = RE_KEY_PEOPLE.search(text)
        if not match:
            return _extracted_field(None)

        raw_people = match.group(1).strip(" ,;:-")
        raw_people = re.sub(r'^(?:include|are|is)\s+', '', raw_people, flags=re.I).strip(" ,;:-")
        
        people_items = [p.strip() for p in re.split(r'[,;]|\band\b', raw_people) if p.strip()]
        if not people_items:
            people_items = [raw_people]

        return _extracted_field(
            value=people_items,
            confidence=0.80,
            evidence=match.group(0),
            method="contextual_rule",
            review_status="valid",
        )

    def _extract_company_name(self, text: str, domain_val: Optional[str] = None) -> Dict[str, Any]:
        """
        Extract company name using contextual evidence and legal suffixes.
        Honors Condition: Do not blindly assume first words are company name.
        Mark ambiguous extractions as review_required.
        """
        # 1. Explicit pattern: "company: Acme Corp"
        match_exp = RE_EXPLICIT_COMPANY.search(text)
        if match_exp:
            comp = match_exp.group(1).strip(" ,;:-")
            if comp:
                return _extracted_field(
                    value=comp.title(),
                    confidence=0.92,
                    evidence=match_exp.group(0),
                    method="explicit_pattern",
                    review_status="valid",
                )

        # 2. Check for legal suffixes (Inc, Ltd, LLC, Corp)
        words = text.split()
        for idx, word in enumerate(words):
            clean_word = word.lower().strip(".,;:-()")
            if clean_word in self.legal_suffixes:
                # Capture company phrase ending at legal suffix (up to 4 words prior)
                start_idx = max(0, idx - 4)
                candidate_words = words[start_idx:idx + 1]
                candidate = " ".join(candidate_words).strip(" ,;:-")
                return _extracted_field(
                    value=candidate.title(),
                    confidence=0.90,
                    evidence=candidate,
                    method="legal_suffix_match",
                    review_status="valid",
                )

        # 3. Contextual prefix before first entity delimiter
        match_prefix = RE_COMPANY_PREFIX.search(text)
        if match_prefix:
            prefix = match_prefix.group(1).strip(" ,;:-")
            prefix_words = prefix.split()
            # If prefix is short and plausible (1 to 4 words)
            if 1 <= len(prefix_words) <= 4:
                # Without explicit label or legal suffix, an inferred prefix
                # must be marked review_required to avoid assuming first words are company name
                is_correlated = False
                if domain_val:
                    clean_dom = domain_val.split('.')[0].lower()
                    if clean_dom in prefix.lower():
                        is_correlated = True

                conf = 0.75 if is_correlated else 0.60
                return _extracted_field(
                    value=prefix.title(),
                    confidence=conf,
                    evidence=prefix,
                    method="contextual_prefix",
                    review_status="review_required",
                )

        # If system cannot reliably identify, return null and missing
        return _extracted_field(None, confidence=0.0, review_status="missing")

    def extract_record(self, text: str, record_id: Any = None) -> Dict[str, Any]:
        """Extract all 11 fields for a single record while preserving original ID and content."""
        if text is None or not isinstance(text, str) or not text.strip():
            # Gracefully handle empty or null content
            return {
                "id": record_id,
                "content": text,
                "company_name": _extracted_field(None),
                "industry": _extracted_field(None),
                "website": _extracted_field(None),
                "domain": _extracted_field(None),
                "country": _extracted_field(None),
                "headquarters": _extracted_field(None),
                "founded_year": _extracted_field(None),
                "employee_count": _extracted_field(None),
                "revenue": _extracted_field(None),
                "key_people": _extracted_field(None),
                "products_services": _extracted_field(None),
            }

        text_clean = unicodedata.normalize("NFKC", text).strip()

        # Step-by-step deterministic extractions
        website_f, domain_f = self._extract_website_and_domain(text_clean)
        domain_str = domain_f.get("value")
        
        founded_f = self._extract_founded_year(text_clean)
        hq_f, hq_ev = self._extract_headquarters(text_clean)
        country_f = self._extract_country(text_clean, hq_evidence=hq_ev)
        employees_f = self._extract_employee_count(text_clean)
        revenue_f = self._extract_revenue(text_clean)
        industry_f = self._extract_industry(text_clean)
        products_f = self._extract_products_services(text_clean)
        people_f = self._extract_key_people(text_clean)
        company_f = self._extract_company_name(text_clean, domain_val=domain_str)

        return {
            "id": record_id,
            "content": text,  # Preserves exact original content
            "company_name": company_f,
            "industry": industry_f,
            "website": website_f,
            "domain": domain_f,
            "country": country_f,
            "headquarters": hq_f,
            "founded_year": founded_f,
            "employee_count": employees_f,
            "revenue": revenue_f,
            "key_people": people_f,
            "products_services": products_f,
        }

    def extract_batch(
        self,
        records: List[Tuple[Any, str]],
    ) -> List[Dict[str, Any]]:
        """Batch extract list of (id, text) tuples."""
        results = []
        for rec_id, text in records:
            results.append(self.extract_record(text=text, record_id=rec_id))
        return results


# ---------------------------------------------------------------------------
# LLM Provider Interfaces (Phase 2 Selective LLM Providers)
# ---------------------------------------------------------------------------

class OllamaExtractionProvider(BaseExtractionProvider):
    """Ollama extraction provider using local qwen3:8b with think: false and two-tier validation."""

    def __init__(
        self,
        model_name: str = "qwen3:8b",
        base_url: str = "http://localhost:11434",
        timeout: int = 15,
    ):
        self.model_name = model_name
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.country_lookup = {k.lower(): v for k, v in COUNTRY_ALIASES.items()}
        for c in KNOWN_COUNTRIES:
            self.country_lookup[c.lower()] = COUNTRY_ALIASES.get(c.lower(), c.title())

    def extract_record(self, text: str, record_id: Any = None) -> Dict[str, Any]:
        """Deterministic extraction followed by selective LLM field resolution."""
        det_record = DeterministicExtractor().extract_record(text, record_id)
        for fld, field_obj in list(det_record.items()):
            if isinstance(field_obj, dict) and field_obj.get("review_status") == "review_required":
                resolved = self.resolve_field(
                    text=text,
                    field_name=fld,
                    current_value=field_obj.get("value"),
                    current_evidence=field_obj.get("evidence"),
                )
                if resolved is not None:
                    det_record[fld] = resolved
        return det_record

    def extract_batch(self, records: List[Tuple[Any, str]]) -> List[Dict[str, Any]]:
        return [self.extract_record(text=text, record_id=rec_id) for rec_id, text in records]

    def resolve_field(
        self,
        text: str,
        field_name: str,
        current_value: Any = None,
        current_evidence: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Targeted single-field resolution using local Ollama (qwen3:8b).
        Enforces Condition 1 (field-aware two-tier grounding) and Condition 2 (strict confidence).
        """
        prompt = (
            f"You are a strict data extraction engine.\n"
            f"Given the source text below, extract ONLY the '{field_name}'.\n\n"
            f"Text: \"{text}\"\n\n"
            f"Rules:\n"
            f"1. Extract ONLY information explicitly present in the text.\n"
            f"2. 'evidence' MUST be the exact verbatim excerpt from the text.\n"
            f"3. 'value' MUST be substantiated by that evidence.\n"
            f"4. If '{field_name}' is not in the text, 'value' MUST be null and 'confidence' MUST be 0.0.\n\n"
            f"Respond with JSON object ONLY:\n"
            f'{{"value": <extracted_value_or_null>, "confidence": <float_between_0.0_and_1.0>, "evidence": "<verbatim_quote_or_null>"}}'
        )

        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {
                "num_ctx": 4096,
                "temperature": 0.1,
                "num_predict": 128,
            },
        }

        try:
            resp = requests.post(
                f"{self.base_url}/api/generate",
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                logger.warning(f"Ollama returned HTTP {resp.status_code}")
                return None

            data = resp.json()
            raw_response = str(data.get("response", "")).strip()
            parsed = json.loads(raw_response)
            if not isinstance(parsed, dict):
                return None

            val = parsed.get("value")
            conf = parsed.get("confidence")
            ev = parsed.get("evidence")

            # Condition 2: Strict confidence validation (no silent clamping)
            if not is_valid_confidence(conf):
                return None

            # Missing handling
            if val is None or val == "":
                return _extracted_field(None, confidence=0.0, method="llm_ollama", review_status="missing")

            # Condition 1: Two-tier field-aware evidence & value validation
            if not validate_value_evidence_support(
                field_name=field_name,
                value=val,
                evidence=ev,
                source_text=text,
                country_lookup=self.country_lookup,
            ):
                return None

            # Safe legitimate normalizations
            if field_name == "founded_year" and isinstance(val, (int, str)):
                try:
                    val = int(str(val).strip())
                except ValueError:
                    return None

            if field_name == "country" and isinstance(val, str):
                val = self.country_lookup.get(val.lower(), val.title())

            if field_name == "company_name" and isinstance(val, str):
                val = val.title()

            return _extracted_field(
                value=val,
                confidence=conf,
                evidence=ev,
                method="llm_ollama",
                review_status="valid",
            )

        except Exception as exc:
            logger.warning(f"Ollama extraction failed gracefully: {exc}")
            return None


class GeminiExtractionProvider(BaseExtractionProvider):
    """Gemini extraction provider with full compatibility and identical validation logic."""

    def __init__(
        self,
        model_name: str = "gemini-3.8-flash",
        timeout: int = 15,
    ):
        self.model_name = model_name
        self.timeout = timeout
        self.country_lookup = {k.lower(): v for k, v in COUNTRY_ALIASES.items()}
        for c in KNOWN_COUNTRIES:
            self.country_lookup[c.lower()] = COUNTRY_ALIASES.get(c.lower(), c.title())

    def extract_record(self, text: str, record_id: Any = None) -> Dict[str, Any]:
        det_record = DeterministicExtractor().extract_record(text, record_id)
        for fld, field_obj in list(det_record.items()):
            if isinstance(field_obj, dict) and field_obj.get("review_status") == "review_required":
                resolved = self.resolve_field(
                    text=text,
                    field_name=fld,
                    current_value=field_obj.get("value"),
                    current_evidence=field_obj.get("evidence"),
                )
                if resolved is not None:
                    det_record[fld] = resolved
        return det_record

    def extract_batch(self, records: List[Tuple[Any, str]]) -> List[Dict[str, Any]]:
        return [self.extract_record(text=text, record_id=rec_id) for rec_id, text in records]

    def resolve_field(
        self,
        text: str,
        field_name: str,
        current_value: Any = None,
        current_evidence: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        prompt = (
            f"You are a strict data extraction engine.\n"
            f"Given the source text below, extract ONLY the '{field_name}'.\n\n"
            f"Text: \"{text}\"\n\n"
            f"Rules:\n"
            f"1. Extract ONLY information explicitly present in the text.\n"
            f"2. 'evidence' MUST be the exact verbatim excerpt from the text.\n"
            f"3. 'value' MUST be substantiated by that evidence.\n"
            f"4. If '{field_name}' is not in the text, 'value' MUST be null and 'confidence' MUST be 0.0.\n\n"
            f"Respond with JSON object ONLY:\n"
            f'{{"value": <extracted_value_or_null>, "confidence": <float_between_0.0_and_1.0>, "evidence": "<verbatim_quote_or_null>"}}'
        )

        try:
            raw_response = None
            if call_gemini:
                raw_response = call_gemini(prompt)
            if not raw_response:
                return None

            cleaned_json = re.sub(r'^```(?:json)?\s*', '', raw_response.strip(), flags=re.I)
            cleaned_json = re.sub(r'```$', '', cleaned_json.strip())
            parsed = json.loads(cleaned_json)
            if not isinstance(parsed, dict):
                return None

            val = parsed.get("value")
            conf = parsed.get("confidence")
            ev = parsed.get("evidence")

            # Condition 2: Strict confidence validation
            if not is_valid_confidence(conf):
                return None

            if val is None or val == "":
                return _extracted_field(None, confidence=0.0, method="llm_gemini", review_status="missing")

            # Condition 1: Two-tier validation
            if not validate_value_evidence_support(
                field_name=field_name,
                value=val,
                evidence=ev,
                source_text=text,
                country_lookup=self.country_lookup,
            ):
                return None

            if field_name == "founded_year" and isinstance(val, (int, str)):
                try:
                    val = int(str(val).strip())
                except ValueError:
                    return None

            if field_name == "country" and isinstance(val, str):
                val = self.country_lookup.get(val.lower(), val.title())

            if field_name == "company_name" and isinstance(val, str):
                val = val.title()

            return _extracted_field(
                value=val,
                confidence=conf,
                evidence=ev,
                method="llm_gemini",
                review_status="valid",
            )

        except Exception as exc:
            logger.warning(f"Gemini extraction failed gracefully: {exc}")
            return None


# ---------------------------------------------------------------------------
# High-Level Extraction Orchestrator with Central Budget & Caching
# ---------------------------------------------------------------------------

def extract_business_information(
    df: pd.DataFrame,
    text_column: Optional[str] = None,
    id_column: Optional[str] = None,
    batch_size: int = 2000,
    provider_type: str = "deterministic",
    llm_provider: Optional[BaseExtractionProvider] = None,
    llm_budget: int = 25,
    shared_cache: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Execute batch business information extraction on a DataFrame.
    
    In Phase 2:
    - Runs high-speed deterministic extraction across all records first.
    - Selectively routes only ambiguous/review_required fields to LLM.
    - Enforces a central 25-call LLM budget (Condition 2).
    - Cache hits do not consume budget.
    - Full two-tier grounding & strict confidence validation.
    """
    start_time = time.perf_counter()

    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return {
            "records": [],
            "metrics": {
                "total_records": 0,
                "execution_seconds": 0.0,
                "records_per_second": 0.0,
                "per_field_coverage": {},
                "review_required_count": 0,
                "llm_metrics": {
                    "provider": provider_type,
                    "calls_made": 0,
                    "cache_hits": 0,
                    "fields_resolved": 0,
                    "failures": 0,
                    "budget_exhausted": False,
                },
            },
        }

    # Locate text column
    if text_column is None or text_column not in df.columns:
        detection = detect_business_text(df)
        if detection["detected_column"]:
            text_column = detection["detected_column"]
        else:
            text_column = "content" if "content" in df.columns else df.columns[0]

    # Locate ID column
    if id_column is None or id_column not in df.columns:
        id_column = "id" if "id" in df.columns else None

    # Deterministic base extractor runs first
    det_extractor = DeterministicExtractor()

    # Determine if selective LLM routing is active
    enable_llm = provider_type in {"ollama", "gemini"} or (llm_provider is not None)
    active_llm_provider = None
    if enable_llm:
        if llm_provider is not None:
            active_llm_provider = llm_provider
        elif provider_type == "ollama":
            active_llm_provider = OllamaExtractionProvider()
        elif provider_type == "gemini":
            active_llm_provider = GeminiExtractionProvider()

    # Central budget tracker and multi-factor cache
    budget = CentralLLMBudget(limit=llm_budget)
    cache: Dict[str, Dict[str, Any]] = shared_cache if shared_cache is not None else {}
    llm_cache_hits = 0
    llm_resolved_fields = 0
    llm_failures = 0
    budget_exhausted = False

    total_records = len(df)
    extracted_records: List[Dict[str, Any]] = []

    # Stream in batches to avoid peak memory inflation
    for start_idx in range(0, total_records, batch_size):
        chunk = df.iloc[start_idx:start_idx + batch_size]
        id_list = chunk[id_column].tolist() if id_column else chunk.index.tolist()
        text_list = chunk[text_column].tolist()
        batch_tuples = [
            (row_id, val if isinstance(val, str) else ("" if (val is None or pd.isna(val)) else str(val)))
            for row_id, val in zip(id_list, text_list)
        ]

        # 1. Deterministic base extraction
        batch_results = det_extractor.extract_batch(batch_tuples)

        # 2. Selective LLM resolution for ambiguous fields
        if active_llm_provider is not None:
            provider_name = getattr(active_llm_provider, "model_name", provider_type)
            for res in batch_results:
                content_text = res.get("content", "")
                if not content_text or not isinstance(content_text, str) or not content_text.strip():
                    continue

                for fld in [
                    "company_name", "industry", "headquarters", "key_people", "products_services"
                ]:
                    field_obj = res.get(fld, {})
                    if not isinstance(field_obj, dict):
                        continue

                    # Only ambiguous fields needing review are routed
                    if field_obj.get("review_status") == "review_required":
                        cache_k = make_cache_key(
                            text=content_text,
                            field_name=fld,
                            provider=provider_type,
                            model=provider_name,
                        )

                        # Check cache (Cache hits DO NOT consume budget!)
                        if cache_k in cache:
                            res[fld] = cache[cache_k]
                            llm_cache_hits += 1
                        else:
                            # Acquire central budget
                            if budget.acquire():
                                resolved = active_llm_provider.resolve_field(
                                    text=content_text,
                                    field_name=fld,
                                    current_value=field_obj.get("value"),
                                    current_evidence=field_obj.get("evidence"),
                                )
                                if resolved is not None:
                                    res[fld] = resolved
                                    cache[cache_k] = resolved
                                    llm_resolved_fields += 1
                                else:
                                    llm_failures += 1
                                    # Fall back cleanly to deterministic result
                            else:
                                budget_exhausted = True
                                # Budget reached: retain deterministic result safely

        extracted_records.extend(batch_results)

    # Accumulate field coverage and review statistics
    field_counts = {
        "company_name": 0,
        "industry": 0,
        "website": 0,
        "domain": 0,
        "country": 0,
        "headquarters": 0,
        "founded_year": 0,
        "employee_count": 0,
        "revenue": 0,
        "key_people": 0,
        "products_services": 0,
    }
    review_required_count = 0

    for res in extracted_records:
        has_review = False
        for fld in field_counts:
            field_obj = res.get(fld, {})
            if field_obj.get("value") is not None:
                field_counts[fld] += 1
            if field_obj.get("review_status") == "review_required":
                has_review = True
        if has_review:
            review_required_count += 1

    execution_time = time.perf_counter() - start_time
    rps = round(total_records / execution_time, 2) if execution_time > 0 else 0.0

    coverage_percentages = {
        fld: round((cnt / total_records) * 100.0, 2) if total_records > 0 else 0.0
        for fld, cnt in field_counts.items()
    }

    return {
        "records": extracted_records,
        "metrics": {
            "total_records": total_records,
            "text_column": text_column,
            "id_column": id_column,
            "execution_seconds": round(execution_time, 4),
            "records_per_second": rps,
            "field_counts": field_counts,
            "per_field_coverage": coverage_percentages,
            "review_required_count": review_required_count,
            "clean_extraction_count": total_records - review_required_count,
            "llm_metrics": {
                "provider": provider_type if active_llm_provider else "none",
                "model": getattr(active_llm_provider, "model_name", "none") if active_llm_provider else "none",
                "calls_made": budget.count if active_llm_provider else 0,
                "cache_hits": llm_cache_hits,
                "fields_resolved": llm_resolved_fields,
                "failures": llm_failures,
                "budget_exhausted": budget_exhausted,
            },
        },
    }


__all__ = [
    "detect_business_text",
    "extract_business_information",
    "BaseExtractionProvider",
    "DeterministicExtractor",
    "OllamaExtractionProvider",
    "GeminiExtractionProvider",
    "CentralLLMBudget",
    "make_cache_key",
    "validate_value_evidence_support",
    "is_valid_confidence",
]
