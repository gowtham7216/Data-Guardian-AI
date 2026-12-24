"""Human-reviewed schema mapping helpers for the active analysis context."""

from typing import Any, Dict, Optional

from app.data_profiler import EXPECTED_FIELDS


VALID_STATUSES = {"suggested", "confirmed", "rejected", "unmapped", "review_required"}


def _column_profile(profile: Dict[str, Any], source_column: str) -> Dict[str, Any]:
    return next(
        (column for column in profile.get("columns", []) if column.get("source_column") == source_column),
        {},
    )


def _compatible(field: str, source_column: str, profile: Dict[str, Any]) -> bool:
    column = _column_profile(profile, source_column)
    name = str(column.get("normalized_name", source_column)).lower()
    inferred_type = column.get("inferred_type")

    if field == "email":
        return not ("id" in name or inferred_type in {"integer", "float"})
    if field == "phone":
        if inferred_type in {"date", "datetime", "float", "boolean"}:
            return False
        if any(token in name for token in ("company", "organization", "email", "date", "time", "year", "rate", "score", "tenure")):
            return False
        if ("id" in name.split("_") or name.endswith("_id")) and not any(
            hint in name for hint in ("phone", "mobile", "tel", "dial", "fax", "cell")
        ):
            return False
        return True
    if field == "company":
        return not any(token in name for token in ("email", "phone", "mobile", "telephone"))
    return True


def suggested_mapping(profile: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    for field in EXPECTED_FIELDS:
        suggestion = (profile.get("schema") or {}).get(field)
        source_column = suggestion.get("source_column") if suggestion else None
        confidence = float(suggestion.get("mapping_confidence", 0.0)) if suggestion else 0.0
        if not source_column:
            status = "unmapped"
        elif confidence < 0.65 or not _compatible(field, source_column, profile):
            status = "review_required"
        else:
            status = "suggested"
        result[field] = {
            "source_column": source_column if status != "review_required" or source_column else None,
            "status": status,
            "confidence": round(confidence, 4),
        }
    return result


def validate_mapping(
    mapping: Any,
    profile: Dict[str, Any],
) -> tuple[Optional[Dict[str, str]], list[Dict[str, Any]]]:
    if not isinstance(mapping, dict):
        raise ValueError("mapping must be an object")

    valid_fields = set(EXPECTED_FIELDS)
    unknown_fields = sorted(set(mapping) - valid_fields)
    if unknown_fields:
        raise ValueError(f"Invalid business field(s): {', '.join(unknown_fields)}")

    available_columns = {
        column.get("source_column")
        for column in profile.get("columns", [])
        if column.get("source_column") is not None
    }
    normalized: Dict[str, str] = {}
    assigned: Dict[str, str] = {}
    warnings: list[Dict[str, Any]] = []

    for field, source_column in mapping.items():
        if source_column is None or source_column == "":
            continue
        if not isinstance(source_column, str):
            raise ValueError(f"Source column for '{field}' must be a string or null")
        if source_column not in available_columns:
            raise ValueError(f"Source column does not exist: {source_column}")
        if source_column in assigned:
            raise ValueError(
                f"Source column '{source_column}' is assigned to both '{assigned[source_column]}' and '{field}'"
            )
        if not _compatible(field, source_column, profile):
            raise ValueError(f"Column '{source_column}' is not semantically compatible with '{field}'")
        assigned[source_column] = field
        normalized[field] = source_column

    for field in EXPECTED_FIELDS:
        if field not in normalized:
            normalized[field] = None

    for field, source_column in normalized.items():
        if source_column is None:
            continue
        column = _column_profile(profile, source_column)
        confidence = float((profile.get("schema") or {}).get(field, {}).get("mapping_confidence", 0.0))
        if confidence < 0.65:
            warnings.append({
                "type": "low_confidence_mapping",
                "field": field,
                "column": source_column,
                "severity": "MEDIUM",
                "message": f"Mapping for '{field}' to '{source_column}' requires review.",
            })
        if not column:
            warnings.append({
                "type": "mapping_profile_missing",
                "field": field,
                "column": source_column,
                "severity": "MEDIUM",
                "message": f"No profiler details were found for '{source_column}'.",
            })

    return normalized, warnings


def confirmed_mapping(
    mapping: Dict[str, Optional[str]],
    profile: Dict[str, Any],
    previous: Optional[Dict[str, Dict[str, Any]]] = None,
    partial_fields: Optional[Any] = None,
) -> Dict[str, Dict[str, Any]]:
    previous = previous or {}
    result: Dict[str, Dict[str, Any]] = {}
    profile_schema = profile.get("schema") or {}
    target_set = set(partial_fields) if partial_fields is not None else None
    for field in EXPECTED_FIELDS:
        old = previous.get(field) or {}
        if target_set is not None and field not in target_set:
            result[field] = dict(old) if old else {
                "source_column": None,
                "status": "unmapped",
                "confidence": 0.0,
            }
            continue
        source_column = mapping.get(field)
        if source_column is None:
            status = "rejected" if old.get("source_column") or old.get("status") in {"suggested", "review_required", "confirmed", "rejected"} else "unmapped"
            confidence = 0.0
        else:
            status = "confirmed"
            detected_col = profile_schema.get(field, {}).get("source_column")
            if detected_col == source_column:
                confidence = float(profile_schema.get(field, {}).get("mapping_confidence", old.get("confidence", 1.0)))
            else:
                confidence = float(old.get("confidence") or 1.0) if old.get("source_column") == source_column else 1.0
        result[field] = {
            "source_column": source_column,
            "status": status,
            "confidence": round(confidence, 4),
        }
    return result


__all__ = ["confirmed_mapping", "suggested_mapping", "validate_mapping"]
