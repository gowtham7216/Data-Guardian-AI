"""Deterministic schema-aware profiling for business datasets."""

import math
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd


EXPECTED_FIELDS = [
    "company",
    "title",
    "email",
    "phone",
    "domain",
    "website",
    "country",
    "industry",
    "job_function",
]

ALIASES = {
    "company": {
        "company", "company_name", "organization", "organization_name",
        "organisation", "organisation_name", "business_name", "account_name",
        "account", "org", "org_name", "vendor", "vendor_name",
        "supplier", "supplier_name", "client", "client_name",
        "employer", "firm", "company_legal_name", "legal_name",
        "merchant", "merchant_name",
    },
    "email": {
        "email", "email_address", "contact_email", "work_email",
        "email_1", "email1", "primary_email", "business_email",
        "official_email", "corporate_email", "e_mail",
    },
    "phone": {
        "phone", "phone_number", "mobile", "mobile_number", "telephone",
        "contact_number", "phone_1", "phone1", "primary_phone",
        "work_phone", "direct_phone", "business_phone", "tel",
    },
    "title": {
        "title", "job_title", "designation", "role", "position",
        "role_title", "job_role", "contact_title", "occupation",
    },
    "domain": {
        "domain", "company_domain", "email_domain",
        "website_domain", "web_domain", "root_domain", "primary_domain",
    },
    "website": {
        "website", "website_url", "company_website", "url",
        "homepage", "home_page", "web", "site", "company_url",
        "org_website", "url_address",
    },
    "country": {
        "country", "country_name", "nation", "location_country",
        "country_code", "hq_country", "billing_country", "shipping_country",
        "region_country",
    },
    "industry": {"industry", "sector", "business_sector", "vertical", "sub_industry", "category", "industry_type"},
    "job_function": {"job_function", "function", "department", "job_category", "dept", "division"},
}

COUNTRY_ALIASES = {
    "usa": "united states", "us": "united states", "u.s.a": "united states",
    "u.s.": "united states", "united states of america": "united states",
    "uk": "united kingdom", "u.k": "united kingdom", "great britain": "united kingdom",
    "england": "united kingdom", "canada": "canada", "india": "india",
    "germany": "germany", "france": "france", "australia": "australia",
    "united states": "united states", "united kingdom": "united kingdom",
}
KNOWN_COUNTRIES = set(COUNTRY_ALIASES.values())
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DOMAIN_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$", re.I)
URL_PATTERN = re.compile(r"^(?:https?://|www\.)[a-z0-9.-]+\.[a-z]{2,}(?:/.*)?$", re.I)
PHONE_PATTERN = re.compile(r"^[\d\s+()./-]+$")
DATE_LIKE_PATTERN = re.compile(
    r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T\s].*)?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$"
)
NON_PHONE_NAME_TOKENS = (
    "date",
    "time",
    "timestamp",
    "followup",
    "created",
    "updated",
    "year",
    "rate",
    "score",
    "percent",
    "pct",
    "tenure",
    "attendance",
    "count",
    "total",
    "amount",
    "price",
    "revenue",
    "budget",
)
PHONE_NAME_HINTS = ("phone", "mobile", "tel", "dial", "fax", "cell")


def _clean_scalar(value: Any) -> Any:
    if value is None:
        return None
    try:
        missing = pd.isna(value)
        if isinstance(missing, bool) and missing:
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _text(value: Any) -> str:
    value = _clean_scalar(value)
    return "" if value is None else str(value).strip()


def _normalize_name(name: Any) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", str(name).strip().lower())
    return re.sub(r"_+", "_", text).strip("_")


def _is_email(value: Any) -> bool:
    return bool(EMAIL_PATTERN.match(_text(value).lower()))


def _is_phone(value: Any) -> bool:
    text = _text(value)
    if not text or DATE_LIKE_PATTERN.match(text):
        return False
    digits = re.sub(r"\D", "", text)
    return bool(PHONE_PATTERN.match(text) and 7 <= len(digits) <= 15)


def _is_domain(value: Any) -> bool:
    text = _text(value)
    return bool(text and "@" not in text and "/" not in text and not text.lower().startswith("www.") and DOMAIN_PATTERN.match(text))


def _is_url(value: Any) -> bool:
    return bool(URL_PATTERN.match(_text(value)))


def _is_country(value: Any) -> bool:
    return _text(value).lower() in COUNTRY_ALIASES


def _content_scores(values: List[Any]) -> Dict[str, float]:
    if not values:
        return {field: 0.0 for field in ("email", "phone", "domain", "website", "country")}
    count = len(values)
    return {
        "email": sum(_is_email(value) for value in values) / count,
        "phone": sum(_is_phone(value) for value in values) / count,
        "domain": sum(_is_domain(value) for value in values) / count,
        "website": sum(_is_url(value) for value in values) / count,
        "country": sum(_is_country(value) for value in values) / count,
    }


def _infer_type(values: List[Any]) -> str:
    if not values:
        return "empty"
    if all(isinstance(value, bool) for value in values):
        return "boolean"
    if all(isinstance(value, (int,)) and not isinstance(value, bool) for value in values):
        return "integer"
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
        return "float"

    texts = [_text(value) for value in values]
    lowered = {text.lower() for text in texts}
    if lowered and lowered <= {"true", "false", "yes", "no", "0", "1"}:
        return "boolean"

    numeric = pd.to_numeric(pd.Series(texts), errors="coerce")
    if numeric.notna().all():
        return "integer" if all(float(value).is_integer() for value in numeric) else "float"

    date_like = sum(bool(re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", text)) for text in texts)
    if date_like == len(texts):
        parsed = pd.to_datetime(pd.Series(texts), errors="coerce")
        if parsed.notna().all():
            return "datetime" if any("T" in text or ":" in text for text in texts) else "date"

    types = {type(value).__name__ for value in values}
    return "string" if len(types) == 1 and all(isinstance(value, str) for value in values) else "mixed"


def _profile_sample(values: List[Any], limit: int = 2000) -> List[Any]:
    if len(values) <= limit:
        return values
    step = max(1, len(values) // limit)
    return values[::step][:limit]


def _build_column_profile(
    df: pd.DataFrame, column: Any, series: Optional[pd.Series] = None
) -> Tuple[Dict[str, Any], List[Any]]:
    series = df[column] if series is None else series
    row_count = len(df)

    if row_count <= 2500:
        raw_values = series.tolist()
        non_null = [value for value in raw_values if _clean_scalar(value) is not None and _text(value) != ""]
        distinct = list(dict.fromkeys(_text(value) for value in non_null))
        non_null_count = len(non_null)
        distinct_count = len(distinct)
        sample_distinct = distinct[:5]
        inference_sample = _profile_sample(non_null)
        inferred = _infer_type(inference_sample)
        stats: Dict[str, Any] = {}
        if inferred in {"integer", "float"} and non_null:
            numeric_series = pd.to_numeric(pd.Series(non_null), errors="coerce").dropna()
            if not numeric_series.empty:
                stats = {
                    "min": round(float(numeric_series.min()), 2),
                    "max": round(float(numeric_series.max()), 2),
                    "mean": round(float(numeric_series.mean()), 2),
                }
        elif non_null_count and distinct_count <= 10:
            val_counts = pd.Series([_text(v) for v in non_null]).value_counts(normalize=True).head(5).to_dict()
            stats = {
                "distribution": {str(k): f"{round(v * 100, 1)}%" for k, v in val_counts.items()}
            }
    else:
        cleaned = series.dropna()
        if pd.api.types.is_object_dtype(cleaned.dtype) or pd.api.types.is_string_dtype(cleaned.dtype):
            str_vals = cleaned.astype(str).str.strip()
            non_empty_mask = (str_vals != "") & (~str_vals.str.lower().isin(["nan", "none", "nat"]))
            cleaned = cleaned[non_empty_mask]
            str_vals = str_vals[non_empty_mask]
        else:
            str_vals = cleaned.astype(str)

        non_null_count = int(len(cleaned))
        distinct_count = int(str_vals.nunique()) if non_null_count else 0
        sample_distinct = [_clean_scalar(v) for v in str_vals.drop_duplicates().head(5).tolist()]
        step = max(1, non_null_count // 2000) if non_null_count else 1
        inference_sample = [_clean_scalar(v) for v in cleaned.iloc[::step].head(2000).tolist()]
        inferred = _infer_type(inference_sample)
        stats = {}
        if inferred in {"integer", "float"} and non_null_count:
            numeric_series = pd.to_numeric(cleaned, errors="coerce").dropna()
            if not numeric_series.empty:
                stats = {
                    "min": round(float(numeric_series.min()), 2),
                    "max": round(float(numeric_series.max()), 2),
                    "mean": round(float(numeric_series.mean()), 2),
                }
        elif non_null_count and distinct_count <= 10:
            val_counts = str_vals.value_counts(normalize=True).head(5).to_dict()
            stats = {
                "distribution": {str(k): f"{round(v * 100, 1)}%" for k, v in val_counts.items()}
            }

    uniqueness_ratio = (distinct_count / non_null_count) if non_null_count else 0.0
    cardinality = (
        "empty"
        if not non_null_count
        else ("unique" if distinct_count == non_null_count else "low" if distinct_count <= 10 else "high")
    )

    profile = {
        "source_column": str(column),
        "normalized_name": _normalize_name(column),
        "inferred_type": inferred,
        "null_count": row_count - non_null_count,
        "null_percentage": round(((row_count - non_null_count) / row_count) * 100, 2) if row_count else 0.0,
        "non_null_count": non_null_count,
        "distinct_count": distinct_count,
        "uniqueness_ratio": round(uniqueness_ratio, 4),
        "sample_values": sample_distinct,
        "cardinality": cardinality,
        "is_constant": bool(non_null_count and distinct_count == 1),
        "is_low_cardinality": bool(non_null_count and distinct_count <= 10),
        "stats": stats,
    }
    return profile, inference_sample


def _column_profile(df: pd.DataFrame, column: Any, series: Optional[pd.Series] = None) -> Dict[str, Any]:
    profile, _ = _build_column_profile(df, column, series)
    return profile


def _mapping_for_column(column: Dict[str, Any], values: List[Any]) -> Optional[Dict[str, Any]]:
    normalized_name = column["normalized_name"]
    alias_fields = [field for field, aliases in ALIASES.items() if normalized_name in aliases]
    content = _content_scores(values)

    if alias_fields:
        field = alias_fields[0]
        content_score = content.get(field, 0.0)
        return {
            "source_column": column["source_column"],
            "mapping_method": "alias" if content_score == 0 else "alias_content",
            "mapping_confidence": round(0.9 + content_score * 0.1, 2),
            "alias_score": 1.0,
            "content_score": round(content_score, 4),
            "dtype_score": 1.0 if column["inferred_type"] in {"string", "mixed"} else 0.5,
        }

    candidates = [(field, score) for field, score in content.items() if score >= 0.8]
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[1], reverse=True)
    field, content_score = candidates[0]
    if len(candidates) > 1 and candidates[0][1] - candidates[1][1] < 0.15:
        return None
    if field == "phone":
        tokens = set(normalized_name.split("_"))
        has_phone_hint = any(hint in normalized_name for hint in PHONE_NAME_HINTS)
        if column["inferred_type"] in {"date", "datetime", "float", "boolean"}:
            return None
        if not has_phone_hint and (
            "id" in tokens
            or normalized_name.endswith("_id")
            or any(token in normalized_name for token in NON_PHONE_NAME_TOKENS)
        ):
            return None
    return {
        "source_column": column["source_column"],
        "mapping_method": "content",
        "mapping_confidence": round(content_score * 0.85 + 0.15, 2),
        "alias_score": 0.0,
        "content_score": round(content_score, 4),
        "dtype_score": 1.0 if column["inferred_type"] in {"string", "mixed"} else 0.5,
    }, field


def _warning(warning_type: str, column: Optional[str], severity: str, message: str) -> Dict[str, Any]:
    return {"type": warning_type, "column": column, "severity": severity, "message": message}


def profile_dataframe(df: pd.DataFrame) -> Dict[str, Any]:
    """Return a JSON-safe, deterministic profile without mutating or analyzing duplicates."""
    if df is None or not isinstance(df, pd.DataFrame):
        df = pd.DataFrame()

    columns: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    schema: Dict[str, Optional[Dict[str, Any]]] = {field: None for field in EXPECTED_FIELDS}
    source_names = [str(column) for column in df.columns]
    duplicate_names = {name for name in source_names if source_names.count(name) > 1}

    if len(df) == 0:
        warnings.append(_warning("empty_dataset", None, "HIGH", "Dataset contains no rows."))
    if len(df.columns) == 0:
        warnings.append(_warning("no_columns", None, "HIGH", "Dataset contains no columns."))
    for name in sorted(duplicate_names):
        warnings.append(_warning("duplicate_column_names", name, "HIGH", "Column name appears more than once."))

    for column_index, column in enumerate(df.columns):
        source_column = str(column)
        profile, inference_sample = _build_column_profile(df, source_column, df.iloc[:, column_index])
        columns.append(profile)
        if profile["null_percentage"] >= 50:
            warnings.append(_warning("high_missingness", profile["source_column"], "MEDIUM", "Column has at least 50% missing values."))
        if profile["is_constant"]:
            warnings.append(_warning("constant_column", profile["source_column"], "LOW", "Column contains one non-empty value."))
        elif profile["is_low_cardinality"]:
            warnings.append(_warning("low_cardinality_column", profile["source_column"], "LOW", "Column has ten or fewer distinct non-empty values."))

        mapping_result = _mapping_for_column(profile, inference_sample)
        if mapping_result:
            if isinstance(mapping_result, tuple):
                mapping, field = mapping_result
            else:
                mapping = mapping_result
                field = next((candidate for candidate, aliases in ALIASES.items() if profile["normalized_name"] in aliases), None)
            if field and schema.get(field) is None:
                schema[field] = mapping
            elif field:
                warnings.append(_warning("ambiguous_mapping", profile["source_column"], "MEDIUM", f"Column could map to business field '{field}', but that field is already mapped."))
        elif profile["normalized_name"] in {"company_revenue", "contact_name", "location"} or any(token in profile["normalized_name"] for token in ("company", "contact", "location")):
            warnings.append(_warning("unmapped_business_column", profile["source_column"], "MEDIUM", "Business-looking column was not mapped conservatively."))

    # Context-aware mapping: map generic "name" to "company" only for organization-like tables
    if schema.get("company") is None:
        normalized_cols = {c["normalized_name"]: c for c in columns}
        person_markers = {"first_name", "last_name", "full_name", "given_name", "surname"}
        org_markers = {
            "employees", "number_of_employees", "founded", "organization_id",
            "org_id", "headquarters", "hq", "revenue", "annual_revenue",
        }
        has_org_context = (
            schema.get("website") is not None
            or schema.get("domain") is not None
            or schema.get("industry") is not None
            or bool(org_markers & set(normalized_cols))
        )
        if "name" in normalized_cols and has_org_context and not (person_markers & set(normalized_cols)):
            name_col = normalized_cols["name"]
            if name_col["inferred_type"] in {"string", "mixed"}:
                schema["company"] = {
                    "source_column": name_col["source_column"],
                    "mapping_method": "alias_context",
                    "mapping_confidence": 0.88,
                    "alias_score": 0.85,
                    "content_score": 0.0,
                    "dtype_score": 1.0,
                }

    has_b2b = any(schema[f] is not None for f in EXPECTED_FIELDS)
    missing_expected_fields = [field for field in EXPECTED_FIELDS if schema[field] is None]
    
    # Only report missing business field warnings if the dataset looks like a business CRM/lead table
    if has_b2b:
        for field in missing_expected_fields:
            warnings.append(_warning("missing_expected_field", None, "INFO", f"Expected business field '{field}' was not detected."))

    identifier_candidates = []
    for profile in columns:
        if profile["non_null_count"] and profile["null_percentage"] <= 5 and profile["uniqueness_ratio"] >= 0.95 and profile["inferred_type"] in {"string", "integer", "float"}:
            confidence = min(0.99, round(0.8 + profile["uniqueness_ratio"] * 0.15 - profile["null_percentage"] / 1000, 2))
            identifier_candidates.append({
                "column": profile["source_column"],
                "confidence": confidence,
                "reason": "high uniqueness and low missingness",
            })

    # Detect composite identifier candidates (e.g. ltable_id + rtable_id)
    id_cols = [c["source_column"] for c in columns if any(k in c["normalized_name"] for k in ("id", "key", "code", "num"))]
    if len(id_cols) >= 2 and not any(cand["confidence"] >= 0.95 for cand in identifier_candidates) and len(df) > 1:
        for i in range(len(id_cols)):
            for j in range(i + 1, len(id_cols)):
                col1, col2 = id_cols[i], id_cols[j]
                if not df[[col1, col2]].isna().any().any():
                    comb_uniqueness = len(df[[col1, col2]].drop_duplicates()) / max(1, len(df))
                    if comb_uniqueness >= 0.99:
                        identifier_candidates.append({
                            "column": f"{col1} + {col2}",
                            "confidence": round(comb_uniqueness, 2),
                            "reason": f"composite key ({round(comb_uniqueness * 100, 1)}% unique pair)",
                        })

    is_pair_linkage = ("ltable_id" in df.columns and "rtable_id" in df.columns) or (any("ltable" in c for c in df.columns) and any("rtable" in c for c in df.columns))
    if is_pair_linkage:
        dataset_domain = "Entity Matching / Record Linkage Pair Table"
    elif has_b2b:
        dataset_domain = "B2B Contact & Organization Catalog"
    else:
        dataset_domain = "General Tabular Dataset"

    return {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": columns,
        "schema": schema,
        "warnings": warnings,
        "missing_expected_fields": missing_expected_fields,
        "identifier_candidates": identifier_candidates,
        "dataset_domain": dataset_domain,
    }


__all__ = ["profile_dataframe"]
