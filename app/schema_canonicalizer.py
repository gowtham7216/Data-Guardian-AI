"""Apply confirmed schema mappings to a validation-only dataframe copy."""

from typing import Any, Dict, Optional

import pandas as pd

from app.data_profiler import EXPECTED_FIELDS


class SchemaCanonicalizationError(ValueError):
    """Raised when a confirmed schema mapping cannot be applied safely."""


def promote_suggested_mapping(
    mapping: Optional[Dict[str, Any]],
    min_confidence: float = 0.85,
) -> Dict[str, Any]:
    """Promote high-confidence suggested mappings into confirmed entries on a copy."""
    if not isinstance(mapping, dict):
        return {}

    promoted: Dict[str, Any] = {}
    for field, entry in mapping.items():
        if not isinstance(entry, dict):
            continue
        copy_entry = dict(entry)
        status = copy_entry.get("status")
        confidence = float(copy_entry.get("confidence", 0.0) or 0.0)
        if status == "suggested" and copy_entry.get("source_column") and confidence >= min_confidence:
            copy_entry["status"] = "confirmed"
            copy_entry["auto_promoted"] = True
        promoted[field] = copy_entry
    return promoted


def canonicalize_confirmed_mapping(
    original_df: pd.DataFrame,
    mapping: Optional[Dict[str, Any]],
) -> pd.DataFrame:
    """Return a validation copy with only safe, confirmed canonical columns."""
    if original_df is None or not isinstance(original_df, pd.DataFrame):
        raise SchemaCanonicalizationError("original_df must be a pandas DataFrame")

    validation_df = original_df.copy(deep=True)
    warnings = []

    if mapping is None or mapping == {}:
        validation_df.attrs["schema_canonicalization_warnings"] = warnings
        return validation_df
    if not isinstance(mapping, dict):
        raise SchemaCanonicalizationError("mapping must be an object")

    available_columns = set(str(column) for column in original_df.columns)
    assigned_sources = {}
    allowed_fields = set(EXPECTED_FIELDS)

    for field, entry in mapping.items():
        if field not in allowed_fields:
            raise SchemaCanonicalizationError(f"Unsupported canonical field: {field}")
        if not isinstance(entry, dict):
            raise SchemaCanonicalizationError(f"Mapping for '{field}' must be an object")

        status = entry.get("status")
        source_column = entry.get("source_column")
        if status != "confirmed":
            continue
        if not isinstance(source_column, str) or not source_column:
            raise SchemaCanonicalizationError(
                f"Confirmed mapping for '{field}' requires a source_column"
            )
        if source_column not in available_columns:
            if original_df.empty:
                warnings.append({
                    "type": "missing_source_column",
                    "field": field,
                    "column": source_column,
                    "severity": "INFO",
                    "message": f"Source column '{source_column}' was unavailable in the empty dataframe.",
                })
                continue
            raise SchemaCanonicalizationError(
                f"Source column does not exist: {source_column}"
            )
        if source_column in assigned_sources:
            raise SchemaCanonicalizationError(
                f"Source column '{source_column}' is assigned to both "
                f"'{assigned_sources[source_column]}' and '{field}'"
            )
        assigned_sources[source_column] = field

        if field in original_df.columns:
            warnings.append({
                "type": "canonical_column_preserved",
                "field": field,
                "column": source_column,
                "severity": "MEDIUM",
                "message": (
                    f"Canonical column '{field}' already exists; confirmed source "
                    f"column '{source_column}' was not applied."
                ),
            })
            continue

        validation_df[field] = original_df[source_column]

    validation_df.attrs["schema_canonicalization_warnings"] = warnings
    return validation_df


__all__ = [
    "SchemaCanonicalizationError",
    "canonicalize_confirmed_mapping",
    "promote_suggested_mapping",
]
