"""Vectorized full-dataset cleaning and repair pipeline for Data Guardian AI."""

from collections import defaultdict
from dataclasses import asdict, dataclass
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from rapidfuzz.distance import Levenshtein

from app.deduplicator import find_duplicates
from app.validator import (
    CLEAN_INTL_PHONE_PATTERN,
    COUNTRY_ALIASES,
    DATE_CHRONOLOGY_PAIRS,
    EMAIL_REGEX,
    KNOWN_COUNTRIES,
    NON_NEGATIVE_HINTS,
    PERCENT_HINTS,
    UNIVERSAL_MISSING_TOKENS,
)

COUNTRY_CANONICAL_TITLE = {c: c.title() for c in KNOWN_COUNTRIES}
for _alias_k, _alias_v in COUNTRY_ALIASES.items():
    COUNTRY_CANONICAL_TITLE[_alias_v.lower()] = _alias_v
COUNTRY_CANONICAL_TITLE.update({
    "united states": "United States",
    "united kingdom": "United Kingdom",
    "united arab emirates": "United Arab Emirates",
    "trinidad and tobago": "Trinidad and Tobago",
    "bosnia and herzegovina": "Bosnia and Herzegovina",
    "antigua and barbuda": "Antigua and Barbuda",
    "democratic republic of the congo": "Democratic Republic of the Congo",
    "republic of korea": "Korea",
    "south africa": "South Africa",
    "new zealand": "New Zealand",
    "saudi arabia": "Saudi Arabia",
    "sri lanka": "Sri Lanka",
    "costa rica": "Costa Rica",
    "puerto rico": "Puerto Rico",
    "hong kong": "Hong Kong",
})

try:
    import ftfy  # type: ignore

    _HAS_FTFY = True
except Exception:
    ftfy = None
    _HAS_FTFY = False

_NUMBER_WORDS_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_NUMBER_WORDS_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

_CORRUPT_VALUE_TOKENS = {
    "error", "err", "invalid", "invalid_dt", "not-a-date", "not a date",
    "bad", "bad_value", "corrupt", "corrupted", "#div/0!", "#name?", "#num!",
    "nan_val", "n/a", "na", "null", "none", "unknown", "tbd", "maybe",
}

_EMAIL_TLD_TYPOS = (
    (re.compile(r"\.con$", re.IGNORECASE), ".com"),
    (re.compile(r"\.cmo$", re.IGNORECASE), ".com"),
    (re.compile(r"\.ocm$", re.IGNORECASE), ".com"),
    (re.compile(r"\.ogr$", re.IGNORECASE), ".org"),
    (re.compile(r"@(?:gmial|gmai|gnail|gmil)\.com$", re.IGNORECASE), "@gmail.com"),
    (re.compile(r"@(?:yaho|yahooo)\.com$", re.IGNORECASE), "@yahoo.com"),
    (re.compile(r"@(?:outlok|outllok)\.com$", re.IGNORECASE), "@outlook.com"),
    (re.compile(r"@(?:hotmal|hotmai)\.com$", re.IGNORECASE), "@hotmail.com"),
)

_PRESERVE_ACRONYMS = {"LLC", "PLC", "LLP", "USA", "UK", "EU", "AI", "IT", "HR", "VP", "CEO", "CFO", "CTO", "B2B", "B2C"}

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "aol.com",
    "protonmail.com",
    "live.com",
}

SENSITIVE_NO_IMPUTE_HINTS = (
    "id",
    "code",
    "key",
    "uuid",
    "email",
    "phone",
    "mobile",
    "tel",
    "domain",
    "website",
    "url",
    "date",
    "name",
)


@dataclass
class CleaningOptions:
    """Configurable strategy switches for safe and opt-in dataset repairs."""

    normalize_text: bool = True
    standardize_types: bool = True
    standardize_b2b: bool = True
    deduplicate: bool = True
    fix_chronology: bool = False
    impute_missing: bool = False
    clip_outliers: bool = False
    drop_unfixable_rows: bool = False

    @classmethod
    def from_dict(cls, raw: Optional[Dict[str, Any]]) -> "CleaningOptions":
        if not isinstance(raw, dict):
            return cls()
        defaults = cls()
        return cls(
            normalize_text=bool(raw.get("normalize_text", defaults.normalize_text)),
            standardize_types=bool(raw.get("standardize_types", defaults.standardize_types)),
            standardize_b2b=bool(raw.get("standardize_b2b", defaults.standardize_b2b)),
            deduplicate=bool(raw.get("deduplicate", defaults.deduplicate)),
            fix_chronology=bool(raw.get("fix_chronology", defaults.fix_chronology)),
            impute_missing=bool(raw.get("impute_missing", defaults.impute_missing)),
            clip_outliers=bool(raw.get("clip_outliers", defaults.clip_outliers)),
            drop_unfixable_rows=bool(raw.get("drop_unfixable_rows", defaults.drop_unfixable_rows)),
        )


def _parse_numeric_token(val: Any) -> Optional[float]:
    """Parse formatted currency/percent strings, K/M shorthand, and English number words."""
    if val is None:
        return None
    text = str(val).strip()
    if not text:
        return None
    low = text.lower()
    if low in _CORRUPT_VALUE_TOKENS or low in UNIVERSAL_MISSING_TOKENS:
        return None

    # Strip currency, thousands separators, percent, tilde
    cleaned = re.sub(r"[$€£,~%\s]", "", low)
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", cleaned):
        return float(cleaned)

    shorthand = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)(k|m|b)", cleaned)
    if shorthand:
        mult = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}[shorthand.group(2)]
        return float(shorthand.group(1)) * mult

    # Parse English number words up to hundreds (e.g. "two", "forty", "twenty-five", "two hundred")
    word_norm = re.sub(r"[-_]+", " ", low).strip()
    if word_norm in _NUMBER_WORDS_ONES:
        return float(_NUMBER_WORDS_ONES[word_norm])
    if word_norm in _NUMBER_WORDS_TENS:
        return float(_NUMBER_WORDS_TENS[word_norm])
    parts = word_norm.split()
    if len(parts) == 2 and parts[0] in _NUMBER_WORDS_TENS and parts[1] in _NUMBER_WORDS_ONES:
        return float(_NUMBER_WORDS_TENS[parts[0]] + _NUMBER_WORDS_ONES[parts[1]])
    if len(parts) == 2 and parts[0] in _NUMBER_WORDS_ONES and parts[1] == "hundred":
        return float(_NUMBER_WORDS_ONES[parts[0]] * 100)
    return None


def _clean_email_scalar(val: str) -> str:
    """Repair safe email formatting, mailto prefixes, trailing dots, and obvious TLD typos."""
    s = re.sub(r"^mailto:", "", val.strip(), flags=re.IGNORECASE)
    s = re.sub(r"\s+", "", s).strip(".,;<>\"'").lower()
    for pat, repl in _EMAIL_TLD_TYPOS:
        s = pat.sub(repl, s)
    return s


def _clean_phone_scalar(val: str) -> Optional[str]:
    """Normalize valid phone numbers while preserving clean E.164 spaced formatting."""
    text = val.strip()
    if CLEAN_INTL_PHONE_PATTERN.match(text):
        return text
    ext_match = re.search(r"(?i)\s*(?:ext\.?|extension|x)\s*(\d{1,6})$", text)
    base_text = text[: ext_match.start()].strip() if ext_match else text
    ext_digits = ext_match.group(1) if ext_match else ""
    if not re.fullmatch(r"[0-9\s\-+()./]+", base_text):
        return None
    digits = re.sub(r"\D", "", base_text)
    if not (7 <= len(digits) <= 15):
        return None
    return f"{digits} x{ext_digits}" if ext_digits else digits


def _clean_company_scalar(val: str) -> str:
    """Strip junk symbols and fix broken whitespace/all-lowercase company names."""
    s = re.sub(r"[*@#?!~]+", " ", val)
    s = re.sub(r"\s*&\s*", " & ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;:-")
    if not s:
        return val
    # Only title-case when company is entirely lowercase (preserve stylized mixed case)
    if s == s.lower() and len(s) >= 3:
        words = []
        for w in s.split():
            up = w.upper()
            words.append(up if up in _PRESERVE_ACRONYMS else w.capitalize())
        s = " ".join(words)
    return s


def _fix_text_scalar(val: Any) -> Optional[str]:
    """Repair mojibake/Unicode artifacts and collapse extraneous whitespace."""
    if val is None:
        return None
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    text = str(val)
    if _HAS_FTFY:
        text = ftfy.fix_text(text)
    elif any(marker in text for marker in ("Ã", "Â", "â€", "\ufffd")):
        try:
            recovered = text.encode("latin-1").decode("utf-8")
            text = recovered
        except Exception:
            pass
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text or text.lower() in UNIVERSAL_MISSING_TOKENS:
        return None
    return text


def _canonical_to_source(schema_mapping: Optional[Dict[str, Any]], columns: pd.Index) -> Dict[str, str]:
    """Extract canonical -> existing DataFrame column lookup from mapping."""
    resolved: Dict[str, str] = {}
    col_set = set(columns)
    if isinstance(schema_mapping, dict):
        for field, entry in schema_mapping.items():
            src = None
            if isinstance(entry, str):
                src = entry
            elif isinstance(entry, dict) and entry.get("status") != "rejected":
                src = entry.get("source_column") or entry.get("column")
            if src and src in col_set:
                resolved[field] = src

    for standard in ("company", "title", "email", "phone", "domain", "website", "country"):
        if standard not in resolved and standard in col_set:
            resolved[standard] = standard
    return resolved


def _record_changes(
    stats: Dict[str, Any],
    indices: Any,
    col: str,
    originals: Any,
    corrected: Any,
    reason: str,
    correction_type: str,
    confidence: float = 0.95,
    review_status: str = "auto_applied",
) -> None:
    """Append before-and-after cell changes to stats['change_log'] efficiently."""
    log: List[Dict[str, Any]] = stats["change_log"]
    max_log = stats.get("max_change_log", 20000)
    remaining = max_log - len(log)
    if remaining <= 0:
        return
    idx_list = list(indices)[:remaining]
    orig_list = list(originals)[:remaining] if not isinstance(originals, (str, int, float, type(None))) else [originals] * len(idx_list)
    corr_list = list(corrected)[:remaining] if not isinstance(corrected, (str, int, float, type(None))) else [corrected] * len(idx_list)
    for r_id, orig_v, corr_v in zip(idx_list, orig_list, corr_list):
        log.append({
            "row_id": int(r_id),
            "column": str(col),
            "original_value": None if pd.isna(orig_v) else orig_v,
            "corrected_value": None if pd.isna(corr_v) else corr_v,
            "reason": reason,
            "correction_type": correction_type,
            "confidence": round(float(confidence), 2),
            "review_status": review_status,
        })


def _is_missing_series(series: pd.Series) -> pd.Series:
    if series.empty:
        return pd.Series(dtype=bool, index=series.index)
    if pd.api.types.is_numeric_dtype(series):
        return series.isna()
    lowered = series.astype(str).str.strip().str.lower()
    return series.isna() | lowered.isin(UNIVERSAL_MISSING_TOKENS)


def _pipe_normalize_text_and_nulls(df: pd.DataFrame, stats: Dict[str, Any]) -> pd.DataFrame:
    """Standardize whitespace, Unicode/mojibake, and universal placeholder null tokens."""
    col_changes: Dict[str, int] = stats["column_changes"]
    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue

        not_na = series.notna()
        if not not_na.any():
            continue

        raw_str = series[not_na].astype(str)
        lowered = raw_str.str.strip().str.lower()
        token_missing = lowered.isin(UNIVERSAL_MISSING_TOKENS)
        missing_token_count = int(token_missing.sum())

        # Vectorized fast-path when no mojibake characters appear in sample
        sample_joined = " ".join(raw_str.head(200).tolist())
        needs_unicode_repair = _HAS_FTFY or any(m in sample_joined for m in ("Ã", "Â", "â€", "\ufffd"))

        if needs_unicode_repair:
            cleaned = series[not_na].map(_fix_text_scalar)
            changed_ws = int(((cleaned.notna()) & (cleaned != raw_str)).sum())
            stats["whitespace_fixed"] += changed_ws
            stats["missing_tokens_normalized"] += missing_token_count
            col_changes[col] += changed_ws + missing_token_count
            out = series.copy()
            out.loc[not_na] = cleaned
            df[col] = out
        else:
            collapsed = raw_str.str.replace(r"\s+", " ", regex=True).str.strip()
            valid_mask = ~token_missing
            ws_changed = int((valid_mask & (collapsed != raw_str)).sum())
            if ws_changed > 0 or missing_token_count > 0:
                out = series.astype(object).copy()
                ws_idx = raw_str.index[valid_mask & (collapsed != raw_str)]
                if len(ws_idx) > 0:
                    _record_changes(
                        stats,
                        ws_idx,
                        col,
                        raw_str.loc[ws_idx],
                        collapsed.loc[ws_idx],
                        "Collapsed and trimmed extra whitespace",
                        "text_normalization",
                        0.99,
                    )
                if missing_token_count > 0:
                    miss_idx = raw_str.index[token_missing]
                    _record_changes(
                        stats,
                        miss_idx,
                        col,
                        raw_str.loc[miss_idx],
                        [None] * len(miss_idx),
                        "Normalized missing placeholder token to null",
                        "missing_normalization",
                        0.98,
                    )
                out.loc[raw_str.index[valid_mask]] = collapsed[valid_mask]
                if missing_token_count > 0:
                    out.loc[raw_str.index[token_missing]] = None
                df[col] = out
                stats["whitespace_fixed"] += ws_changed
                stats["missing_tokens_normalized"] += missing_token_count
                col_changes[col] += ws_changed + missing_token_count

    return df


def _pipe_standardize_types_and_categories(
    df: pd.DataFrame,
    b2b_source_cols: set[str],
    stats: Dict[str, Any],
) -> pd.DataFrame:
    """Vectorized standardization for numeric symbols, mixed dates, booleans, and category typos."""
    col_changes: Dict[str, int] = stats["column_changes"]

    for col in df.columns:
        series = df[col]
        if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
            continue

        miss_mask = _is_missing_series(series)
        non_missing = series[~miss_mask]
        total_valid = len(non_missing)
        if total_valid < 3:
            continue

        text_vals = non_missing.astype(str).str.strip()

        # 1. Strip currency/percent/K-M shorthand, parse number words, and clear corrupt numeric tokens
        if str(col) not in b2b_source_cols:
            numeric_direct = pd.to_numeric(non_missing, errors="coerce")
            num_ratio = int(numeric_direct.notna().sum()) / total_valid
            # Also check sample for disguised numeric strings ("$25k", "forty") if direct ratio is moderate
            if num_ratio < 0.60:
                sample_parsed = non_missing.head(200).map(_parse_numeric_token)
                sample_ratio = int(sample_parsed.notna().sum()) / max(1, min(total_valid, 200))
            else:
                sample_ratio = num_ratio

            if num_ratio >= 0.60 or sample_ratio >= 0.60:
                bad_idx = numeric_direct[numeric_direct.isna()].index
                if len(bad_idx) > 0:
                    unique_bad = text_vals.loc[bad_idx].unique().tolist()
                    reparsed_map = {raw: _parse_numeric_token(raw) for raw in unique_bad}
                    mapped_vals = text_vals.loc[bad_idx].map(reparsed_map)
                    valid_new = mapped_vals.dropna()
                    combined_valid = int(numeric_direct.notna().sum()) + len(valid_new)

                    if combined_valid / total_valid >= 0.70:
                        out = series.astype(object).copy()
                        changed = 0
                        if not valid_new.empty:
                            whole_direct = numeric_direct.dropna()
                            is_all_int = (whole_direct % 1 == 0).all() and (valid_new % 1 == 0).all()
                            formatted_new = valid_new.astype("int64") if is_all_int else valid_new
                            _record_changes(
                                stats,
                                valid_new.index,
                                col,
                                non_missing.loc[valid_new.index],
                                formatted_new,
                                "Parsed formatted numeric/currency/unit value",
                                "type_standardization",
                                0.95,
                            )
                            out.loc[valid_new.index] = formatted_new
                            changed += len(valid_new)

                        unparsed_idx = mapped_vals[mapped_vals.isna()].index
                        if len(unparsed_idx) > 0:
                            _record_changes(
                                stats,
                                unparsed_idx,
                                col,
                                non_missing.loc[unparsed_idx],
                                [None] * len(unparsed_idx),
                                "Cleared unparseable corrupt token in numeric column",
                                "type_standardization",
                                0.90,
                            )
                            out.loc[unparsed_idx] = None
                            changed += len(unparsed_idx)

                        if changed > 0:
                            df[col] = out
                            stats["types_standardized"] += changed
                            col_changes[col] += changed
                        continue

        # 2. Universal date standardization -> ISO YYYY-MM-DD + clear corrupt unparseable date tokens
        sample_head = text_vals.head(250)
        date_like_sample = float(
            sample_head.str.match(
                r"^(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[T\s].*)?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}(?:\s.*)?|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{2,4}|\d{1,2}[-\s][A-Za-z]{3,9}[-\s]\d{2,4})$"
            ).mean()
        )
        if date_like_sample >= 0.55:
            parsed_dates = pd.to_datetime(text_vals, errors="coerce", format="mixed")
            valid_dates = parsed_dates.dropna()
            if len(valid_dates) / total_valid >= 0.65:
                iso_formatted = valid_dates.dt.strftime("%Y-%m-%d")
                diff_mask = iso_formatted != text_vals.loc[valid_dates.index]
                fix_idx = diff_mask[diff_mask].index
                bad_date_idx = parsed_dates[parsed_dates.isna()].index
                if len(fix_idx) > 0 or len(bad_date_idx) > 0:
                    out = series.astype(object).copy()
                    changed = 0
                    if len(fix_idx) > 0:
                        _record_changes(
                            stats,
                            fix_idx,
                            col,
                            non_missing.loc[fix_idx],
                            iso_formatted.loc[fix_idx],
                            "Standardized date to ISO YYYY-MM-DD",
                            "date_standardization",
                            0.96,
                        )
                        out.loc[fix_idx] = iso_formatted.loc[fix_idx]
                        changed += len(fix_idx)
                    if len(bad_date_idx) > 0:
                        _record_changes(
                            stats,
                            bad_date_idx,
                            col,
                            non_missing.loc[bad_date_idx],
                            [None] * len(bad_date_idx),
                            "Cleared invalid unparseable date token",
                            "date_standardization",
                            0.90,
                        )
                        out.loc[bad_date_idx] = None
                        changed += len(bad_date_idx)
                    df[col] = out
                    stats["types_standardized"] += changed
                    col_changes[col] += changed
                continue

        # 3. Boolean standardization -> canonical dominant form + nullify non-boolean garbage ("maybe")
        lowered_vals = text_vals.str.lower()
        boolean_vocab = {"true", "false", "yes", "no", "y", "n", "0", "1"}
        bool_mask = lowered_vals.isin(boolean_vocab)
        bool_coverage = int(bool_mask.sum()) / total_valid
        if bool_coverage >= 0.75 and lowered_vals[bool_mask].nunique() >= 2:
            canonical_true = "True" if lowered_vals.isin({"true", "false"}).sum() > lowered_vals.isin({"yes", "no", "y", "n"}).sum() else "Yes"
            canonical_false = "False" if canonical_true == "True" else "No"
            bool_map = {
                "true": canonical_true,
                "yes": canonical_true,
                "y": canonical_true,
                "1": canonical_true,
                "false": canonical_false,
                "no": canonical_false,
                "n": canonical_false,
                "0": canonical_false,
            }
            mapped = lowered_vals.map(bool_map)
            diff_mask = mapped.notna() & (mapped != text_vals)
            fix_idx = diff_mask[diff_mask].index
            garbage_idx = lowered_vals[~bool_mask].index
            if len(fix_idx) > 0 or len(garbage_idx) > 0:
                out = series.astype(object).copy()
                changed = 0
                if len(fix_idx) > 0:
                    out.loc[fix_idx] = mapped.loc[fix_idx]
                    changed += len(fix_idx)
                if len(garbage_idx) > 0:
                    out.loc[garbage_idx] = None
                    changed += len(garbage_idx)
                df[col] = out
                stats["types_standardized"] += changed
                col_changes[col] += changed
            continue

        # Masked PII columns (e.g. "B**** K*******"): fix leaked lowercase initials instead of skipping
        if (sample_head.str.match(r"^[A-Za-z]\*+(?:\s+[A-Za-z]\*+)+$").mean()) >= 0.70:
            needs_cap = text_vals.str.match(r"^[a-z]\*+(?:\s+[A-Za-z]\*+)+$") | text_vals.str.contains(r"\s[a-z]\*+", regex=True)
            if needs_cap.any():
                fixed_masked = text_vals[needs_cap].str.replace(
                    r"(?:^|\s)[a-z]", lambda m: m.group(0).upper(), regex=True
                )
                diff_mask = fixed_masked != text_vals.loc[fixed_masked.index]
                fix_idx = diff_mask[diff_mask].index
                if len(fix_idx) > 0:
                    out = series.astype(object).copy()
                    out.loc[fix_idx] = fixed_masked.loc[fix_idx]
                    df[col] = out
                    changed = len(fix_idx)
                    stats["typos_and_casing_fixed"] += changed
                    col_changes[col] += changed
            continue

        # 4. Categorical casing & rare typo resolution (up to 250 distinct values)
        distinct_raw = int(text_vals.nunique())
        if 2 <= distinct_raw <= 250 and total_valid >= 20:
            norm_counts = lowered_vals.value_counts()
            min_dom = (
                max(5, int(total_valid * 0.005))
                if len(norm_counts) <= 25
                else max(4, int(total_valid * 0.003))
            )
            if total_valid < 50:
                min_dom = max(3, min_dom)
            dominant = [k for k, cnt in norm_counts.items() if cnt >= min_dom]
            if dominant and (int(norm_counts.loc[dominant].sum()) / total_valid) >= 0.75:
                modes = text_vals.groupby(lowered_vals).agg(lambda s: s.value_counts().index[0])
                canonical_map: Dict[str, str] = {dom: str(modes.loc[dom]) for dom in dominant}

                for variant, cnt in norm_counts.items():
                    if cnt < min_dom and len(variant) >= 2:
                        max_dist = 2 if len(variant) >= 5 else 1
                        matches = [
                            dom
                            for dom in dominant
                            if variant != dom
                            and abs(len(variant) - len(dom)) <= max_dist
                            and Levenshtein.distance(variant, dom) <= max_dist
                        ]
                        if len(matches) == 1:
                            canonical_map[variant] = canonical_map[matches[0]]

                mapped_vals = lowered_vals.map(canonical_map)
                diff_mask = mapped_vals.notna() & (mapped_vals != text_vals)
                fix_idx = diff_mask[diff_mask].index
                if len(fix_idx) > 0:
                    _record_changes(
                        stats,
                        fix_idx,
                        col,
                        non_missing.loc[fix_idx],
                        mapped_vals.loc[fix_idx],
                        "Normalized category casing/typo to dominant canonical value",
                        "category_standardization",
                        0.92,
                    )
                    out = series.astype(object).copy()
                    out.loc[fix_idx] = mapped_vals.loc[fix_idx]
                    df[col] = out
                    changed = len(fix_idx)
                    stats["typos_and_casing_fixed"] += changed
                    col_changes[col] += changed

    return df


def _pipe_standardize_b2b(
    df: pd.DataFrame,
    canon_map: Dict[str, str],
    stats: Dict[str, Any],
) -> pd.DataFrame:
    """Vectorized normalization for mapped B2B fields and safe cross-column inference."""
    col_changes: Dict[str, int] = stats["column_changes"]

    company_col = canon_map.get("company")
    email_col = canon_map.get("email")
    phone_col = canon_map.get("phone")
    domain_col = canon_map.get("domain")
    website_col = canon_map.get("website")
    country_col = canon_map.get("country")

    # 0. Company junk symbol & lowercase casing cleanup (preserving legal suffixes)
    if company_col and company_col in df.columns:
        ser = df[company_col]
        valid = ser.notna()
        if valid.any():
            raw = ser[valid].astype(str)
            needs_clean = raw.str.contains(r"[*@#?!~]|\s&\s|\s{2,}", regex=True) | (raw == raw.str.lower())
            if needs_clean.any():
                target_idx = raw.index[needs_clean]
                cleaned_co = raw.loc[target_idx].map(_clean_company_scalar)
                diff = cleaned_co != raw.loc[target_idx]
                if diff.any():
                    out = ser.astype(object).copy()
                    fix_idx = diff[diff].index
                    _record_changes(
                        stats,
                        fix_idx,
                        company_col,
                        raw.loc[fix_idx],
                        cleaned_co.loc[fix_idx],
                        "Normalized company casing/punctuation without altering identity",
                        "b2b_standardization",
                        0.94,
                    )
                    out.loc[fix_idx] = cleaned_co.loc[fix_idx]
                    df[company_col] = out
                    cnt = len(fix_idx)
                    stats["b2b_standardized"] += cnt
                    col_changes[company_col] += cnt

    # 1. Email lowercase, mailto/space stripping & obvious TLD typo repair
    if email_col and email_col in df.columns:
        ser = df[email_col]
        valid = ser.notna()
        if valid.any():
            raw = ser[valid].astype(str)
            # Fast-path: lowercase first, only run scalar TLD/mailto clean where non-lowercase or suspicious
            fixed = raw.str.strip().str.lower()
            suspicious = fixed.str.contains(r"mailto:|\s|\.(?:con|cmo|ocm|ogr)$|@(?:gmial|gmai|gnail|gmil|yaho|yahooo|outlok|outllok|hotmal|hotmai)\.com$|[.,;<>\"']$", regex=True)
            if suspicious.any():
                susp_idx = fixed.index[suspicious]
                fixed.loc[susp_idx] = raw.loc[susp_idx].map(_clean_email_scalar)
            changed = fixed != raw
            if changed.any():
                fix_idx = raw.index[changed]
                _record_changes(
                    stats,
                    fix_idx,
                    email_col,
                    raw.loc[fix_idx],
                    fixed.loc[fix_idx],
                    "Lowercased/trimmed email and repaired deterministic formatting",
                    "b2b_standardization",
                    0.96,
                )
                out = ser.astype(object).copy()
                out.loc[fix_idx] = fixed.loc[fix_idx]
                df[email_col] = out
                cnt = int(changed.sum())
                stats["b2b_standardized"] += cnt
                col_changes[email_col] += cnt

    # 2. Phone normalization (preserve clean international E.164, normalize messy punctuation)
    if phone_col and phone_col in df.columns:
        ser = df[phone_col]
        valid = ser.notna()
        if valid.any():
            raw = ser[valid].astype(str)
            unique_phones = raw.unique().tolist()
            phone_map = {p: _clean_phone_scalar(p) for p in unique_phones}
            mapped = raw.map(phone_map)
            changed = mapped.notna() & (mapped != raw)
            if changed.any():
                fix_idx = raw.index[changed]
                _record_changes(
                    stats,
                    fix_idx,
                    phone_col,
                    raw.loc[fix_idx],
                    mapped.loc[fix_idx],
                    "Standardized phone formatting",
                    "b2b_standardization",
                    0.95,
                )
                out = ser.astype(object).copy()
                out.loc[fix_idx] = mapped.loc[fix_idx]
                df[phone_col] = out
                cnt = int(changed.sum())
                stats["b2b_standardized"] += cnt
                col_changes[phone_col] += cnt

    # 3. Domain normalization + safe cross-column inference ONLY when domain is missing
    if domain_col and domain_col in df.columns:
        ser = df[domain_col].astype(object).copy()
        valid = ser.notna()
        if valid.any():
            raw = ser[valid].astype(str)
            cleaned_dom = (
                raw.str.strip()
                .str.lower()
                .str.replace(r"^https?://(www\.)?", "", regex=True)
                .str.replace(r"/.*$", "", regex=True)
            )
            changed = cleaned_dom != raw
            if changed.any():
                fix_idx = raw.index[changed]
                _record_changes(
                    stats,
                    fix_idx,
                    domain_col,
                    raw.loc[fix_idx],
                    cleaned_dom.loc[fix_idx],
                    "Normalized domain host format",
                    "b2b_standardization",
                    0.96,
                )
                ser.loc[fix_idx] = cleaned_dom.loc[fix_idx]
                cnt = int(changed.sum())
                stats["b2b_standardized"] += cnt
                col_changes[domain_col] += cnt

        if email_col and email_col in df.columns:
            miss_dom = _is_missing_series(ser)
            if miss_dom.any():
                em_vals = df.loc[miss_dom, email_col].dropna().astype(str).str.strip().str.lower()
                valid_em = em_vals[em_vals.str.match(EMAIL_REGEX)]
                if not valid_em.empty:
                    inferred = valid_em.str.split("@").str[-1]
                    corporate = inferred[~inferred.isin(FREE_EMAIL_DOMAINS)]
                    if not corporate.empty:
                        _record_changes(
                            stats,
                            corporate.index,
                            domain_col,
                            [None] * len(corporate),
                            corporate,
                            "Inferred missing domain from corporate email",
                            "b2b_standardization",
                            0.90,
                        )
                        ser.loc[corporate.index] = corporate
                        cnt = len(corporate)
                        stats["b2b_standardized"] += cnt
                        col_changes[domain_col] += cnt
        df[domain_col] = ser

    # 4. Website protocol normalization + recover missing website from clean domain
    if website_col and website_col in df.columns:
        ser = df[website_col].astype(object).copy()
        miss = _is_missing_series(ser)
        valid = ~miss
        if valid.any():
            raw = ser[valid].astype(str).str.strip()
            needs_proto = (~raw.str.lower().str.startswith(("http://", "https://"))) & raw.str.contains(r"\.[a-z]{2,}", regex=True) & (~raw.str.contains(r"[!\s]", regex=True))
            if needs_proto.any():
                fix_idx = raw.index[needs_proto]
                fixed = "https://" + raw.loc[fix_idx].str.lstrip("/").str.lower()
                _record_changes(
                    stats,
                    fix_idx,
                    website_col,
                    raw.loc[fix_idx],
                    fixed,
                    "Prepended missing https:// protocol to website URL",
                    "b2b_standardization",
                    0.96,
                )
                ser.loc[fix_idx] = fixed
                cnt = int(needs_proto.sum())
                stats["b2b_standardized"] += cnt
                col_changes[website_col] += cnt

        if domain_col and domain_col in df.columns and miss.any():
            dom_vals = df.loc[miss, domain_col].dropna().astype(str).str.strip().str.lower()
            valid_dom = dom_vals[dom_vals.str.match(r"^[a-z0-9.-]+\.[a-z]{2,}$")]
            if not valid_dom.empty:
                inferred_web = "https://" + valid_dom
                _record_changes(
                    stats,
                    valid_dom.index,
                    website_col,
                    [None] * len(valid_dom),
                    inferred_web,
                    "Inferred missing website URL from clean domain",
                    "b2b_standardization",
                    0.88,
                )
                ser.loc[valid_dom.index] = inferred_web
                cnt = len(valid_dom)
                stats["b2b_standardized"] += cnt
                col_changes[website_col] += cnt
        df[website_col] = ser

    # 5. Country alias & casing canonicalization ("usa" -> "United States", "IN" -> "India", "FRANCE" -> "France")
    if country_col and country_col in df.columns:
        ser = df[country_col]
        miss = _is_missing_series(ser)
        valid = ~miss
        if valid.any():
            raw = ser[valid].astype(str).str.strip()
            lowered_country = raw.str.lower()
            country_lookup = {**COUNTRY_CANONICAL_TITLE, **COUNTRY_ALIASES}
            mapped = lowered_country.map(country_lookup)
            changed = mapped.notna() & (mapped != raw)
            if changed.any():
                fix_idx = raw.index[changed]
                _record_changes(
                    stats,
                    fix_idx,
                    country_col,
                    raw.loc[fix_idx],
                    mapped.loc[fix_idx],
                    "Canonicalized country name/abbreviation",
                    "b2b_standardization",
                    0.98,
                )
                out = ser.astype(object).copy()
                out.loc[fix_idx] = mapped.loc[fix_idx]
                df[country_col] = out
                cnt = int(changed.sum())
                stats["b2b_standardized"] += cnt
                col_changes[country_col] += cnt

    return df


def _pipe_fix_chronology(df: pd.DataFrame, stats: Dict[str, Any]) -> pd.DataFrame:
    """Optionally swap reversed paired date columns (e.g. end_date < start_date)."""
    col_changes: Dict[str, int] = stats["column_changes"]
    lookup = {str(c).lower().replace(" ", "_"): c for c in df.columns}
    for start_key, end_key in DATE_CHRONOLOGY_PAIRS:
        sc = lookup.get(start_key)
        ec = lookup.get(end_key)
        if not sc or not ec:
            continue
        s_parsed = pd.to_datetime(df[sc], errors="coerce", format="mixed")
        e_parsed = pd.to_datetime(df[ec], errors="coerce", format="mixed")
        reversed_mask = s_parsed.notna() & e_parsed.notna() & (e_parsed < s_parsed)
        if reversed_mask.any():
            idx = df.index[reversed_mask]
            start_orig = df.loc[idx, sc].copy()
            end_orig = df.loc[idx, ec].copy()
            df.loc[idx, sc] = end_orig
            df.loc[idx, ec] = start_orig
            cnt = len(idx) * 2
            stats["types_standardized"] += cnt
            col_changes[sc] += len(idx)
            col_changes[ec] += len(idx)
    return df


def _pipe_clip_outliers(df: pd.DataFrame, stats: Dict[str, Any]) -> pd.DataFrame:
    """Opt-in semantic outlier repair (negative values on non-negative fields, >100% rates, age > 120)."""
    col_changes: Dict[str, int] = stats["column_changes"]
    for col in df.columns:
        col_low = str(col).lower()
        numeric = pd.to_numeric(df[col], errors="coerce")
        if int(numeric.notna().sum()) < 5:
            continue

        out = df[col].astype(object).copy()
        changed_here = 0

        if any(h in col_low for h in NON_NEGATIVE_HINTS):
            neg = numeric.notna() & (numeric < 0)
            if neg.any():
                out.loc[neg] = None
                changed_here += int(neg.sum())

        if any(h in col_low for h in PERCENT_HINTS):
            between_0_100 = int(((numeric >= 0) & (numeric <= 100)).sum())
            if between_0_100 / max(1, int(numeric.notna().sum())) >= 0.70:
                over = numeric.notna() & (numeric > 100)
                if over.any():
                    out.loc[over] = 100
                    changed_here += int(over.sum())

        if col_low in {"age", "customer_age", "user_age"} or col_low.endswith("_age"):
            over_age = numeric.notna() & (numeric > 120)
            if over_age.any():
                out.loc[over_age] = None
                changed_here += int(over_age.sum())

        if changed_here > 0:
            df[col] = out
            stats["outliers_repaired"] += changed_here
            col_changes[col] += changed_here

    return df


def _pipe_impute_missing(
    df: pd.DataFrame,
    b2b_source_cols: set[str],
    stats: Dict[str, Any],
) -> pd.DataFrame:
    """Opt-in safe imputation (median for numeric, mode for low-cardinality non-sensitive strings)."""
    col_changes: Dict[str, int] = stats["column_changes"]
    for col in df.columns:
        col_low = str(col).lower()
        if str(col) in b2b_source_cols or any(tok in col_low for tok in SENSITIVE_NO_IMPUTE_HINTS):
            continue

        miss = _is_missing_series(df[col])
        miss_count = int(miss.sum())
        if miss_count == 0 or miss_count == len(df):
            continue

        non_miss = df.loc[~miss, col]
        numeric = pd.to_numeric(non_miss, errors="coerce")
        if int(numeric.notna().sum()) / max(1, len(non_miss)) >= 0.85:
            med = numeric.median()
            if pd.notna(med):
                fill_val = int(med) if (numeric.dropna() % 1 == 0).all() and float(med).is_integer() else round(float(med), 4)
                out = df[col].astype(object).copy()
                out.loc[miss] = fill_val
                df[col] = out
                stats["cells_imputed"] += miss_count
                col_changes[col] += miss_count
                continue

        if 1 <= int(non_miss.astype(str).nunique()) <= 50:
            mode_series = non_miss.mode()
            if not mode_series.empty:
                out = df[col].astype(object).copy()
                out.loc[miss] = mode_series.iloc[0]
                df[col] = out
                stats["cells_imputed"] += miss_count
                col_changes[col] += miss_count

    return df


def _collect_manual_review_items(
    df: pd.DataFrame,
    canon_map: Dict[str, str],
    uncertain_dups: List[Dict[str, Any]],
    limit: int = 1000,
) -> List[Dict[str, Any]]:
    """Collect uncertain cross-field mismatches and uncertain duplicate candidates for manual review."""
    items: List[Dict[str, Any]] = []
    email_col = canon_map.get("email")
    domain_col = canon_map.get("domain")
    website_col = canon_map.get("website")

    if domain_col and domain_col in df.columns and ((email_col and email_col in df.columns) or (website_col and website_col in df.columns)):
        indices = df.index.tolist()
        domains = df[domain_col].tolist()
        emails = df[email_col].tolist() if email_col and email_col in df.columns else [None] * len(df)
        websites = df[website_col].tolist() if website_col and website_col in df.columns else [None] * len(df)
        for idx, dom, em, web in zip(indices, domains, emails, websites):
            if len(items) >= limit:
                break
            d_host = re.sub(r"^https?://(www\.)?", "", str(dom).strip().lower()).split("/")[0] if dom is not None and pd.notna(dom) else ""
            w_host = re.sub(r"^https?://(www\.)?", "", str(web).strip().lower()).split("/")[0] if web is not None and pd.notna(web) else ""
            e_str = str(em).strip().lower() if em is not None and pd.notna(em) else ""
            e_host = e_str.split("@")[-1] if "@" in e_str and "." in e_str.split("@")[-1] else ""

            if d_host and e_host and d_host != e_host:
                items.append({
                    "row_id": int(idx),
                    "column": email_col,
                    "original_value": em,
                    "corrected_value": None,
                    "reason": f"Email domain '{e_host}' mismatches company domain '{d_host}'",
                    "correction_type": "cross_field_mismatch",
                    "confidence": 0.45,
                    "review_status": "manual_review",
                })
            elif d_host and w_host and "!" not in w_host and d_host != w_host:
                items.append({
                    "row_id": int(idx),
                    "column": domain_col,
                    "original_value": dom,
                    "corrected_value": None,
                    "reason": f"Domain '{d_host}' mismatches website host '{w_host}'",
                    "correction_type": "cross_field_mismatch",
                    "confidence": 0.45,
                    "review_status": "manual_review",
                })

    for pair in uncertain_dups:
        if len(items) >= limit:
            break
        items.append({
            "row_id": int(pair.get("row_1", 0)),
            "column": "row",
            "original_value": pair.get("company_1"),
            "corrected_value": f"Candidate match row #{int(pair.get('row_2', 0)) + 1}: {pair.get('company_2')}",
            "reason": pair.get("match_reason") or "Uncertain fuzzy duplicate candidate",
            "correction_type": "uncertain_duplicate",
            "confidence": float(pair.get("confidence", 0.7)),
            "review_status": "manual_review",
        })
    return items


def _pipe_deduplicate_golden_record(
    df: pd.DataFrame,
    schema_mapping: Optional[Dict[str, Any]],
    stats: Dict[str, Any],
) -> pd.DataFrame:
    """Resolve confirmed high-confidence duplicates via golden-record survivorship, leaving uncertain matches for review."""
    if len(df) <= 1:
        return df

    before_rows = len(df)
    merged_cells = 0

    dedup_df = df.copy(deep=False)
    if schema_mapping:
        dedup_df.attrs["confirmed_schema_mapping"] = schema_mapping
    all_pairs = find_duplicates(dedup_df) or []
    confirmed_pairs = [
        p for p in all_pairs
        if p.get("classification") == "duplicate" and float(p.get("confidence", 0.0)) >= 0.85
    ]
    uncertain_pairs = [
        p for p in all_pairs
        if p.get("classification") == "review" or (p.get("classification") == "duplicate" and float(p.get("confidence", 0.0)) < 0.85)
    ]
    stats["uncertain_duplicate_pairs"] = uncertain_pairs

    if confirmed_pairs:
        parent: Dict[int, int] = {}

        def _find(x: int) -> int:
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        def _union(a: int, b: int) -> None:
            parent.setdefault(a, a)
            parent.setdefault(b, b)
            ra, rb = _find(a), _find(b)
            if ra != rb:
                parent[rb] = ra

        for pair in confirmed_pairs:
            r1, r2 = pair.get("row_1"), pair.get("row_2")
            if isinstance(r1, int) and isinstance(r2, int) and r1 in df.index and r2 in df.index:
                _union(r1, r2)

        clusters: Dict[int, List[int]] = defaultdict(list)
        for node in parent:
            clusters[_find(node)].append(node)

        to_drop: List[int] = []
        non_null_counts = df.notna().sum(axis=1)
        for members in clusters.values():
            if len(members) < 2:
                continue
            members_sorted = sorted(members, key=lambda idx: (-int(non_null_counts.loc[idx]), idx))
            winner = members_sorted[0]
            for donor in members_sorted[1:]:
                for col in df.columns:
                    if pd.isna(df.at[winner, col]) and pd.notna(df.at[donor, col]):
                        donor_val = df.at[donor, col]
                        df.at[winner, col] = donor_val
                        merged_cells += 1
                        stats["column_changes"][col] += 1
                        _record_changes(
                            stats,
                            [winner],
                            col,
                            [None],
                            [donor_val],
                            f"Filled missing value from duplicate record #{donor + 1}",
                            "deduplication_merge",
                            0.94,
                        )
                to_drop.append(donor)

        if to_drop:
            df = df.drop(index=to_drop)

    # 2. Full-dataset exact duplicate drop across all rows
    df = df.drop_duplicates(keep="first").reset_index(drop=True)
    removed = before_rows - len(df)
    stats["duplicates_removed"] += max(0, removed)
    stats["b2b_standardized"] += merged_cells
    return df


def clean_dataframe_full(
    df: pd.DataFrame,
    confirmed_schema_mapping: Optional[Dict[str, Any]] = None,
    options: Optional[Dict[str, Any]] = None,
    max_change_log: int = 20000,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Run deterministic, vectorized cleaning across 100% of rows and return (cleaned_df, summary)."""
    started = time.perf_counter()
    opts = CleaningOptions.from_dict(options)
    cleaned = df.copy()
    rows_before = len(cleaned)

    canon_map = _canonical_to_source(confirmed_schema_mapping, cleaned.columns)
    b2b_source_cols = set(canon_map.values())

    stats: Dict[str, Any] = {
        "rows_before": rows_before,
        "rows_after": rows_before,
        "missing_tokens_normalized": 0,
        "whitespace_fixed": 0,
        "types_standardized": 0,
        "typos_and_casing_fixed": 0,
        "b2b_standardized": 0,
        "duplicates_removed": 0,
        "cells_imputed": 0,
        "outliers_repaired": 0,
        "column_changes": defaultdict(int),
        "change_log": [],
        "max_change_log": max_change_log,
        "uncertain_duplicate_pairs": [],
        "options": asdict(opts),
    }

    if not cleaned.empty:
        if opts.normalize_text:
            cleaned = cleaned.pipe(_pipe_normalize_text_and_nulls, stats)
        if opts.standardize_types:
            cleaned = cleaned.pipe(_pipe_standardize_types_and_categories, b2b_source_cols, stats)
        if opts.standardize_b2b and canon_map:
            cleaned = cleaned.pipe(_pipe_standardize_b2b, canon_map, stats)
        if opts.fix_chronology:
            cleaned = cleaned.pipe(_pipe_fix_chronology, stats)
        if opts.clip_outliers:
            cleaned = cleaned.pipe(_pipe_clip_outliers, stats)
        if opts.impute_missing:
            cleaned = cleaned.pipe(_pipe_impute_missing, b2b_source_cols, stats)
        if opts.deduplicate:
            cleaned = cleaned.pipe(_pipe_deduplicate_golden_record, confirmed_schema_mapping, stats)
        if opts.drop_unfixable_rows:
            before_drop = len(cleaned)
            min_non_null = max(1, (len(cleaned.columns) + 1) // 2)
            cleaned = cleaned.dropna(thresh=min_non_null).reset_index(drop=True)
            stats["rows_quarantined"] = max(0, before_drop - len(cleaned))

    cleaned = cleaned.where(pd.notnull(cleaned), None)
    manual_review_items = _collect_manual_review_items(
        cleaned,
        canon_map,
        stats.get("uncertain_duplicate_pairs", []),
    )

    col_change_list = [
        {"column": str(col), "changes": int(cnt)}
        for col, cnt in sorted(stats["column_changes"].items(), key=lambda kv: (-kv[1], str(kv[0])))
        if cnt > 0
    ]
    total_cells_cleaned = (
        stats["missing_tokens_normalized"]
        + stats["whitespace_fixed"]
        + stats["types_standardized"]
        + stats["typos_and_casing_fixed"]
        + stats["b2b_standardized"]
        + stats["cells_imputed"]
        + stats["outliers_repaired"]
    )

    summary: Dict[str, Any] = {
        "rows_before": rows_before,
        "rows_after": len(cleaned),
        "cells_cleaned": total_cells_cleaned,
        "missing_tokens_normalized": stats["missing_tokens_normalized"],
        "whitespace_fixed": stats["whitespace_fixed"],
        "types_standardized": stats["types_standardized"],
        "typos_and_casing_fixed": stats["typos_and_casing_fixed"],
        "b2b_standardized": stats["b2b_standardized"],
        "duplicates_removed": stats["duplicates_removed"],
        "cells_imputed": stats["cells_imputed"],
        "outliers_repaired": stats["outliers_repaired"],
        "rows_quarantined": stats.get("rows_quarantined", 0),
        "column_changes": col_change_list[:15],
        "change_log_count": len(stats["change_log"]),
        "change_log": stats["change_log"],
        "manual_review_count": len(manual_review_items),
        "manual_review_items": manual_review_items,
        "options": stats["options"],
        "duration_seconds": round(time.perf_counter() - started, 4),
    }
    return cleaned, summary
