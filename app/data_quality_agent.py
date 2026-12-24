"""
Hardened AI-Powered Data Quality Guardian Agent

This flow deliberately uses deterministic validation and rule-based corrections
before asking Ollama for anything. It only sends uncertain records to the LLM,
records the source of each suggestion, and tracks LLM usage metrics.
"""

import hashlib
import json
import math
import re
import time
from typing import Any, Dict, List, Optional

import pandas as pd
from rapidfuzz.distance import Levenshtein

from app.ai_cleaner import _safe_json_from_response, call_llama
from app.data_profiler import profile_dataframe
from app.deduplicator import find_duplicates
from app.schema_canonicalizer import canonicalize_confirmed_mapping
from app.llm_config import (
    LARGE_DATASET_THRESHOLD,
    LLM_CACHE_SIZE,
    LLM_REQUEST_BUDGET_PER_ANALYSIS,
    MAX_LLM_ROWS_PER_ANALYSIS,
)
from app.validator import (
    UNIVERSAL_MISSING_TOKENS,
    _chronological_date_mask,
    summarize_universal_metrics,
    summarize_validation_issues,
    validate_custom_rules,
    validate_rows,
)


QUALITY_EXPECTED_FIELDS = ["company", "title", "email", "phone", "domain", "website", "country"]
QUALITY_SCORE_WEIGHTS = {
    "completeness": 0.35,
    "validity": 0.35,
    "uniqueness": 0.20,
    "consistency": 0.10,
}


# -----------------------------
# Utility: JSON sanitizer
# -----------------------------
def json_safe(obj: Any):
    if hasattr(obj, "item") and not isinstance(obj, (bytes, bytearray)):
        try:
            obj = obj.item()
        except Exception:
            pass
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(v) for v in obj]
    return obj


class DataQualityAgent:
    def __init__(
        self,
        df: pd.DataFrame,
        confirmed_schema_mapping: Optional[Dict] = None,
        custom_rules: Optional[List[Dict[str, Any]]] = None,
    ):
        self.df = df.copy()
        self.confirmed_schema_mapping = confirmed_schema_mapping
        self.custom_rules = list(custom_rules or [])
        self.validation_df = self.df
        self.canonical_to_source: Dict[str, str] = {}
        self.excluded_source_columns: List[str] = []
        if isinstance(confirmed_schema_mapping, dict):
            for field, entry in confirmed_schema_mapping.items():
                if isinstance(entry, dict) and entry.get("status") == "confirmed":
                    src = entry.get("source_column")
                    if isinstance(src, str) and src in self.df.columns:
                        self.canonical_to_source[field] = src
                        if field not in self.df.columns:
                            self.excluded_source_columns.append(src)
        self._universal_metrics: Optional[Dict[str, Any]] = None
        self._extra_universal_metrics: Optional[Dict[str, Any]] = None
        self._extra_columns: List[str] = []
        self._custom_missing_rows: set[int] = set()
        self._custom_invalid_rows: set[int] = set()
        self._custom_extra_invalid_cells: int = 0
        self._last_consistency_violations: int = 0
        self.issues: List[Dict] = []
        self.duplicates: List[Any] = []
        self.suggestions: List[Dict] = []
        self.llm_cache: Dict[str, Dict[str, Any]] = {}
        self.llm_stats = {
            "total_records": 0,
            "records_sent_to_llm": 0,
            "llm_call_count": 0,
            "cache_hits": 0,
            "llm_time_seconds": 0.0,
            "analysis_time_seconds": 0.0,
            "correction_success_rate": 0.0,
        }
        self._llm_rows = set()
        self._llm_calls = 0
        self._cache_hits = 0
        self._llm_time = 0.0

    def analyze(self) -> Dict:
        analysis_start = time.perf_counter()
        profile = profile_dataframe(self.df)
        self.validation_df = canonicalize_confirmed_mapping(
            self.df,
            self.confirmed_schema_mapping,
        )
        excluded_sources = list(self.excluded_source_columns)
        self.issues = validate_rows(
            self.validation_df,
            exclude_columns=excluded_sources,
            custom_rules=self.custom_rules,
        ) or []

        dedup_df = self.df.copy(deep=False)
        dedup_df.attrs["confirmed_schema_mapping"] = self.confirmed_schema_mapping
        self.duplicates = find_duplicates(dedup_df) or []

        has_business_fields = any(field in self.validation_df.columns for field in QUALITY_EXPECTED_FIELDS)
        excluded_set = set(QUALITY_EXPECTED_FIELDS) | set(excluded_sources)
        self._extra_columns = [col for col in self.validation_df.columns if col not in excluded_set]

        custom_missing_rows = pd.Series(False, index=self.validation_df.index)
        custom_invalid_rows = pd.Series(False, index=self.validation_df.index)
        custom_extra_invalid = 0
        custom_extra_missing = 0
        if self.custom_rules:
            custom_issues, custom_missing_rows, custom_invalid_rows = validate_custom_rules(
                self.validation_df, self.custom_rules, max_issues_per_rule=len(self.validation_df) + 1
            )
            for c_iss in custom_issues:
                if c_iss.get("field") not in QUALITY_EXPECTED_FIELDS:
                    if c_iss.get("status") == "missing":
                        custom_extra_missing += 1
                    elif c_iss.get("status") == "invalid":
                        custom_extra_invalid += 1
        self._custom_missing_rows = {int(i) for i in self.validation_df.index[custom_missing_rows].tolist()}
        self._custom_invalid_rows = {int(i) for i in self.validation_df.index[custom_invalid_rows].tolist()}
        self._custom_extra_invalid_cells = custom_extra_invalid

        if not has_business_fields:
            self._universal_metrics = summarize_universal_metrics(self.validation_df, return_masks=True)
            if self.custom_rules:
                self._universal_metrics["missing_cells"] += custom_extra_missing
                self._universal_metrics["invalid_cells"] += custom_extra_invalid
                self._universal_metrics["missing_row_mask"] = (
                    self._universal_metrics["missing_row_mask"] | custom_missing_rows
                )
                self._universal_metrics["invalid_row_mask"] = (
                    self._universal_metrics["invalid_row_mask"] | custom_invalid_rows
                )
                self._universal_metrics["affected_row_mask"] = (
                    self._universal_metrics["affected_row_mask"] | custom_missing_rows | custom_invalid_rows
                )
                self._universal_metrics["missing_rows"] = int(self._universal_metrics["missing_row_mask"].sum())
                self._universal_metrics["invalid_rows"] = int(self._universal_metrics["invalid_row_mask"].sum())
                self._universal_metrics["affected_rows"] = int(self._universal_metrics["affected_row_mask"].sum())
            self._extra_universal_metrics = None
        else:
            self._universal_metrics = None
            has_entity_key = any(
                field in self.validation_df.columns for field in ("company", "email", "phone", "domain", "website")
            )
            self._extra_universal_metrics = (
                summarize_universal_metrics(
                    self.validation_df,
                    columns=self._extra_columns,
                    include_duplicate_rows=not has_entity_key,
                    return_masks=True,
                )
                if self._extra_columns
                else None
            )
            if self._extra_universal_metrics is not None and self.custom_rules:
                self._extra_universal_metrics["missing_cells"] += custom_extra_missing
                self._extra_universal_metrics["invalid_cells"] += custom_extra_invalid
                self._extra_universal_metrics["missing_row_mask"] = (
                    self._extra_universal_metrics["missing_row_mask"] | custom_missing_rows
                )
                self._extra_universal_metrics["invalid_row_mask"] = (
                    self._extra_universal_metrics["invalid_row_mask"] | custom_invalid_rows
                )
                self._extra_universal_metrics["affected_row_mask"] = (
                    self._extra_universal_metrics["affected_row_mask"] | custom_missing_rows | custom_invalid_rows
                )
                self._extra_universal_metrics["missing_rows"] = int(
                    self._extra_universal_metrics["missing_row_mask"].sum()
                )
                self._extra_universal_metrics["invalid_rows"] = int(
                    self._extra_universal_metrics["invalid_row_mask"].sum()
                )
                self._extra_universal_metrics["affected_rows"] = int(
                    self._extra_universal_metrics["affected_row_mask"].sum()
                )

        if has_business_fields:
            self._append_cross_field_mismatch_reviews(max_reviews=500)

        self.suggestions = self._generate_corrections()
        validation_summary = summarize_validation_issues(self.validation_df, self.issues)
        row_accounting = self._compute_row_error_accounting()
        validation_summary["missing_fields"] = row_accounting["missing_cells"]
        validation_summary["missing_field_count"] = row_accounting["missing_cells"]
        validation_summary["invalid_fields"] = row_accounting["invalid_cells"]
        validation_summary["invalid_field_count"] = row_accounting["invalid_cells"]
        validation_summary["affected_rows"] = row_accounting["affected_rows"]
        validation_summary["valid_rows"] = row_accounting["clean_rows"]
        if row_accounting["duplicate_rows"] > 0:
            validation_summary["duplicate_rows"] = row_accounting["duplicate_rows"]

        quality_breakdown = self._calculate_quality_breakdown()
        validation_summary["consistency_issues"] = self._last_consistency_violations
        metrics = self._calculate_metrics()
        
        # Merge quality breakdown into metrics, prioritizing breakdown values
        metrics.update(quality_breakdown)
        
        analysis_time = time.perf_counter() - analysis_start

        self.llm_stats = {
            "total_records": len(self.df),
            "records_sent_to_llm": len(self._llm_rows),
            "llm_call_count": self._llm_calls,
            "cache_hits": self._cache_hits,
            "llm_time_seconds": round(self._llm_time, 4),
            "analysis_time_seconds": round(analysis_time, 4),
            "correction_success_rate": self._compute_correction_success_rate(),
        }
        metrics["llm_metrics"] = self.llm_stats
        metrics["validation_summary"] = validation_summary
        metrics["issue_accounting"] = validation_summary
        metrics["missing_field_count"] = validation_summary["missing_field_count"]
        metrics["invalid_field_count"] = validation_summary["invalid_field_count"]
        metrics["corrected_field_count"] = validation_summary["corrected_field_count"]
        metrics["review_required_count"] = validation_summary["review_required_count"]

        # Extract component scores from metrics (guaranteed to exist from quality_breakdown)
        completeness_score = metrics.get("completeness_score", 1.0)
        validity_score = metrics.get("validity_score", 1.0)
        uniqueness_score = metrics.get("uniqueness_score", 1.0)
        consistency_score = metrics.get("consistency_score", 1.0)

        quality_score = round(
            100.0 * (
                QUALITY_SCORE_WEIGHTS["completeness"] * completeness_score
                + QUALITY_SCORE_WEIGHTS["validity"] * validity_score
                + QUALITY_SCORE_WEIGHTS["uniqueness"] * uniqueness_score
                + QUALITY_SCORE_WEIGHTS["consistency"] * consistency_score
            ),
            2,
        )
        metrics["quality_score"] = quality_score

        return json_safe({
            "profile": profile,
            "schema_canonicalization_warnings": self.validation_df.attrs.get(
                "schema_canonicalization_warnings", []
            ),
            "issues": self.issues,
            "duplicates": self.duplicates,
            "suggestions": self.suggestions,
            "quality_score": quality_score,
            "completeness_score": completeness_score,
            "validity_score": validity_score,
            "uniqueness_score": uniqueness_score,
            "consistency_score": consistency_score,
            "quality_breakdown": metrics.get("quality_breakdown", {}),
            "validation_summary": validation_summary,
            "issue_accounting": validation_summary,
            "metrics": metrics,
        })

    def _generate_corrections(self) -> List[Dict]:
        suggestions: List[Dict] = []
        vdf = self.validation_df
        total = len(vdf)
        if total == 0:
            return suggestions

        def _col_vals(col: str) -> List[Any]:
            return vdf[col].tolist() if col in vdf.columns else [None] * total

        def _clean_text(v: Any) -> Optional[str]:
            if v is None:
                return None
            if isinstance(v, str):
                return v.strip() or None
            if isinstance(v, float) and math.isnan(v):
                return None
            return str(v).strip() or None

        target_domain_field = "domain" if "domain" in vdf.columns else "website"
        indices = vdf.index.tolist()
        companies = _col_vals("company")
        domains = _col_vals("domain")
        websites = _col_vals("website")
        industries = _col_vals("industry")
        titles = _col_vals("title")
        emails = _col_vals("email")
        phones = _col_vals("phone")

        company_cache: Dict[str, Optional[Dict]] = {}
        domain_cache: Dict[tuple, Optional[Dict]] = {}
        industry_cache: Dict[str, Optional[Dict]] = {}
        title_cache: Dict[str, Optional[Dict]] = {}
        email_cache: Dict[tuple, Optional[Dict]] = {}
        phone_cache: Dict[str, Optional[Dict]] = {}

        for idx, raw_company, raw_domain, raw_website, raw_industry, raw_title, raw_email, raw_phone in zip(
            indices, companies, domains, websites, industries, titles, emails, phones
        ):
            row_suggestions: Dict[str, Any] = {}

            company = _clean_text(raw_company)
            domain = _clean_text(raw_domain) or _clean_text(raw_website)
            industry = _clean_text(raw_industry)
            title = _clean_text(raw_title)
            email = _clean_text(raw_email)
            phone = _clean_text(raw_phone)

            if company:
                if company in company_cache:
                    company_result = dict(company_cache[company]) if company_cache[company] else None
                else:
                    company_result = self._process_company(company, idx)
                    if company_result and company_result.get("source") in {"rule", "cache"}:
                        company_cache[company] = dict(company_result)
                if company_result:
                    company_result["source_column"] = self.canonical_to_source.get("company", "company")
                    row_suggestions["company"] = company_result

            if domain:
                dkey = (domain, company or "")
                if dkey not in domain_cache:
                    domain_cache[dkey] = self._fix_domain(domain, company or "")
                dom = dict(domain_cache[dkey]) if domain_cache[dkey] else None
                if dom and (dom.get("corrected") != domain or not dom.get("is_valid", True)):
                    dom["source_column"] = self.canonical_to_source.get(target_domain_field, target_domain_field)
                    row_suggestions[target_domain_field] = dom

            if industry:
                if industry not in industry_cache:
                    industry_cache[industry] = self._standardize_industry(industry)
                ind = dict(industry_cache[industry]) if industry_cache[industry] else None
                if ind and ind.get("standardized") != industry:
                    ind["source_column"] = self.canonical_to_source.get("industry", "industry")
                    row_suggestions["industry"] = ind

            if title:
                if title not in title_cache:
                    title_cache[title] = self._map_job_title_to_function(title)
                job = dict(title_cache[title]) if title_cache[title] else None
                if job and job.get("function"):
                    job["source_column"] = self.canonical_to_source.get("job_function", "job_function")
                    row_suggestions["job_function"] = job

            if email:
                ekey = (email, company or "", domain or "")
                if ekey not in email_cache:
                    email_cache[ekey] = self._fix_email(email, company or "", domain or "")
                em = dict(email_cache[ekey]) if email_cache[ekey] else None
                if em and em.get("corrected") != email:
                    em["source_column"] = self.canonical_to_source.get("email", "email")
                    row_suggestions["email"] = em

            if phone:
                if phone not in phone_cache:
                    phone_cache[phone] = self._validate_phone(phone)
                ph = dict(phone_cache[phone]) if phone_cache[phone] else None
                if ph and not ph.get("is_valid", True):
                    ph["source_column"] = self.canonical_to_source.get("phone", "phone")
                    row_suggestions["phone"] = ph

            if row_suggestions:
                suggestions.append({
                    "row": int(idx),
                    "suggestions": json_safe(row_suggestions),
                })

        self._append_universal_corrections(suggestions, max_new=1000)

        if not suggestions and self.issues:
            by_field = {}
            for iss in self.issues:
                f = iss.get("field")
                if f:
                    by_field[f] = by_field.get(f, 0) + 1
            for f, count in list(by_field.items())[:10]:
                suggestions.append({
                    "row": 0,
                    "suggestions": {
                        f: {
                            "original": f"Column '{f}'",
                            "corrected": f"Auto-heal {count} missing/invalid entries",
                            "confidence": 0.88,
                            "source": "rule",
                            "updated": True,
                            "applies_to_cell": False,
                        }
                    }
                })

        return suggestions

    def _append_universal_corrections(self, suggestions: List[Dict], max_new: int = 1000) -> None:
        """Append cell-level rule auto-fixes for extra columns and categorical canonical fields."""
        categorical_targets: List[tuple[str, str, bool]] = [
            (str(col), str(col), True) for col in self._extra_columns
        ]
        if "title" in self.validation_df.columns and "title" not in self._extra_columns:
            categorical_targets.append(
                ("title", self.canonical_to_source.get("title", "title"), False)
            )
        if not categorical_targets or self.validation_df.empty or max_new <= 0:
            return

        by_row: Dict[int, Dict[str, Any]] = {
            int(item["row"]): item["suggestions"]
            for item in suggestions
            if isinstance(item, dict) and item.get("row") is not None and isinstance(item.get("suggestions"), dict)
        }
        added = 0

        def _queue_fix(
            row_idx: int,
            field_name: str,
            source_col_name: str,
            original_val: Any,
            corrected_val: str,
            conf: float,
        ) -> None:
            nonlocal added
            if added >= max_new:
                return
            r = int(row_idx)
            bucket = by_row.get(r)
            if bucket is None:
                bucket = {}
                by_row[r] = bucket
                suggestions.append({"row": r, "suggestions": bucket})
            if field_name not in bucket:
                bucket[field_name] = json_safe({
                    "original": original_val,
                    "corrected": corrected_val,
                    "confidence": conf,
                    "source": "rule",
                    "source_column": source_col_name,
                })
                added += 1

        for col_name, source_col_name, run_numeric_date in categorical_targets:
            if added >= max_new:
                break
            series = self.validation_df[col_name]
            lowered = series.astype(str).str.strip().str.lower()
            non_missing = series[~(series.isna() | lowered.isin(UNIVERSAL_MISSING_TOKENS))]
            total_valid = len(non_missing)
            if total_valid < 5:
                continue

            if run_numeric_date:
                # 1. Numeric symbol stripping (e.g. "$25,000" -> "25000", "20%" -> "20", "~200" -> "200")
                numeric_converted = pd.to_numeric(non_missing, errors="coerce")
                num_ratio = int(numeric_converted.notna().sum()) / total_valid
                if 0.70 <= num_ratio < 1.0:
                    bad_rows = non_missing[numeric_converted.isna()]
                    for idx, raw_val in bad_rows.items():
                        if added >= max_new:
                            break
                        raw_str = str(raw_val).strip()
                        cleaned = re.sub(r"[$€£,~%\s]", "", raw_str)
                        if cleaned and re.fullmatch(r"[-+]?\d+(?:\.\d+)?", cleaned) and cleaned != raw_str:
                            _queue_fix(idx, col_name, source_col_name, raw_val, cleaned, 0.92)
                    continue

                # 2. Mixed date format standardization -> ISO YYYY-MM-DD when ISO dominates
                non_empty_text = non_missing.astype(str).str.strip()
                sample_text = non_empty_text.head(200)
                iso_count = int(sample_text.str.match(r"^\d{4}-\d{1,2}-\d{1,2}$").sum())
                slash_mask = non_empty_text.str.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$")
                if iso_count >= 3 and slash_mask.any():
                    for idx, raw_val in non_empty_text[slash_mask].items():
                        if added >= max_new:
                            break
                        parsed = pd.to_datetime(raw_val, errors="coerce")
                        if pd.notna(parsed):
                            iso_val = parsed.strftime("%Y-%m-%d")
                            if iso_val != raw_val:
                                _queue_fix(idx, col_name, source_col_name, non_missing.loc[idx], iso_val, 0.90)
                    continue
            else:
                non_empty_text = non_missing.astype(str).str.strip()

            # 3. Categorical casing/whitespace + rare typo canonicalization (up to 250 distinct values)
            distinct_raw = int(non_empty_text.nunique())
            if 2 <= distinct_raw <= 250 and total_valid >= 30:
                norm_series = non_empty_text.str.lower()
                norm_counts = norm_series.value_counts()
                min_dom = max(10, int(total_valid * 0.005)) if len(norm_counts) <= 25 else max(6, int(total_valid * 0.003))
                dominant = [k for k, cnt in norm_counts.items() if cnt >= min_dom]
                if dominant and (int(norm_counts.loc[dominant].sum()) / total_valid) >= 0.80:
                    modes = non_empty_text.groupby(norm_series).agg(lambda s: s.value_counts().index[0])
                    canonical_map: Dict[str, str] = {dom: str(modes.loc[dom]) for dom in dominant}

                    typo_map: Dict[str, str] = {}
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
                                typo_map[variant] = canonical_map[matches[0]]

                    raw_series = series.loc[non_missing.index].astype(str)
                    for idx, raw_val in raw_series.items():
                        if added >= max_new:
                            break
                        stripped_val = raw_val.strip()
                        key = stripped_val.lower()
                        target_val = typo_map.get(key) or canonical_map.get(key)
                        if target_val and raw_val != target_val:
                            conf = 0.84 if key in typo_map else 0.94
                            _queue_fix(idx, col_name, source_col_name, non_missing.loc[idx], target_val, conf)

    def _process_company(self, company: str, row_index: int) -> Optional[Dict]:
        rule_result = self._normalize_company_name_rule(company)
        if rule_result and rule_result.get("updated"):
            return {
                **rule_result,
                "source": "rule",
                "confidence": float(rule_result.get("confidence", 0.8)),
            }

        if not self._needs_llm_company(company):
            return None

        cache_key = self._cache_key("company", company)
        if cache_key in self.llm_cache:
            self._cache_hits += 1
            cached = self.llm_cache[cache_key].copy()
            cached["source"] = "cache"
            cached["confidence"] = float(cached.get("confidence", 0.7))
            cached["original"] = company
            return cached

        if self._llm_time >= 12.0:
            return None

        if len(self.df) >= LARGE_DATASET_THRESHOLD and len(self._llm_rows) >= LLM_REQUEST_BUDGET_PER_ANALYSIS:
            return None

        if len(self.df) >= MAX_LLM_ROWS_PER_ANALYSIS and row_index not in self._llm_rows and len(self._llm_rows) >= MAX_LLM_ROWS_PER_ANALYSIS:
            return None

        self._llm_rows.add(int(row_index))
        llm_result = self._llm_company_name(company)
        if not llm_result:
            return None

        self.llm_cache[cache_key] = llm_result
        if len(self.llm_cache) > LLM_CACHE_SIZE:
            self.llm_cache = dict(list(self.llm_cache.items())[-LLM_CACHE_SIZE:])

        llm_result["source"] = "llm"
        llm_result["confidence"] = float(llm_result.get("confidence", 0.5))
        llm_result["original"] = company
        return llm_result

    def _needs_llm_company(self, company: str) -> bool:
        if not company or len(company.strip()) < 3:
            return False
        if company.strip().lower() in UNIVERSAL_MISSING_TOKENS:
            return False

        rule_change = self._normalize_company_name_rule(company)
        if rule_change and rule_change.get("updated"):
            return False

        suspicious_markers = ["@", "/", "_", "*", "?", "!", "#"]
        if any(marker in company for marker in suspicious_markers):
            return True

        return False

    def _llm_company_name(self, company: str) -> Optional[Dict]:
        prompt = f"""
Normalize the company name.
Return ONLY JSON.

Company: "{company}"

{{ "normalized": "...", "confidence": 0.0 }}
"""
        start = time.perf_counter()
        raw = call_llama(prompt)
        self._llm_time += time.perf_counter() - start
        self._llm_calls += 1

        if raw.startswith("Error:"):
            return None

        data = _safe_json_from_response(raw)
        if not isinstance(data, dict):
            return None

        normalized = str(data.get("normalized") or company).strip()
        confidence = float(data.get("confidence", 0.5) or 0.5)
        if not normalized or normalized == company:
            return None

        return {
            "original": company,
            "normalized": normalized,
            "confidence": max(0.0, min(1.0, confidence)),
        }

    def _normalize_company_name_rule(self, company: str) -> Optional[Dict]:
        stripped = re.sub(r"\s+", " ", company.strip())
        if not stripped:
            return None
        if stripped.lower() in UNIVERSAL_MISSING_TOKENS:
            return None

        cleaned = re.sub(r"[*@#?!~]+", " ", stripped)
        cleaned = re.sub(r"\s*&\s*", " & ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;:-")
        if not cleaned:
            return None

        preserves = {"LLC", "PLC", "LLP", "USA", "UK", "EU", "AI", "IT", "HR", "VP", "CEO", "CFO", "CTO", "B2B", "B2C"}
        if cleaned == cleaned.lower() and len(cleaned) >= 3:
            cleaned = " ".join(w.upper() if w.upper() in preserves else w.capitalize() for w in cleaned.split())

        if cleaned == company:
            return None

        return {
            "original": company,
            "normalized": cleaned,
            "confidence": 0.90,
            "updated": True,
        }

    def _fix_domain(self, domain: str, company: str) -> Optional[Dict]:
        d = re.sub(r"^https?://(www\.)?", "", domain.lower()).rstrip("/")
        d = re.sub(r"/.*$", "", d)
        valid = bool(re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", d))

        corrected = d if valid else domain
        if corrected == domain and valid:
            return None

        if valid:
            return {
                "original": domain,
                "corrected": corrected,
                "is_valid": True,
                "confidence": 0.92,
                "source": "rule",
            }

        return {
            "original": domain,
            "corrected": corrected,
            "is_valid": False,
            "confidence": 0.35,
            "source": "rule",
        }

    def _standardize_industry(self, industry: str) -> Optional[Dict]:
        mapping = {
            "Technology": [r"\btech\b", r"\bit\b", r"\bsaas\b", r"\bsoftware\b"],
            "Finance": [r"\bfinance\b", r"\bbank\b", r"\bfintech\b"],
            "Healthcare": [r"\bhealth\b", r"\bmedical\b", r"\bpharma\b"],
            "Retail": [r"\bretail\b", r"\becommerce\b", r"\be-commerce\b"],
        }

        low = industry.strip().lower()
        for k, patterns in mapping.items():
            if low == k.lower():
                return None
            if any(re.search(pat, low) for pat in patterns):
                return {
                    "original": industry,
                    "standardized": k,
                    "confidence": 0.85,
                    "source": "rule",
                }

        return None

    def _map_job_title_to_function(self, title: str) -> Optional[Dict]:
        rules = {
            "Sales": ["sales", "account"],
            "Marketing": ["marketing", "seo"],
            "Engineering": ["engineer", "developer"],
            "Leadership": ["ceo", "cto", "cfo", "vp"],
        }

        t = title.lower()
        for func, keys in rules.items():
            if any(k in t for k in keys):
                return {
                    "title": title,
                    "function": func,
                    "confidence": 0.8,
                    "source": "rule",
                }

        return None

    def _fix_email(self, email: str, company: str, domain: str) -> Optional[Dict]:
        value = email.strip()
        lower = value.lower()
        valid = bool(re.match(r"^[^@]+@[^@]+\.[^@]+$", lower))

        if valid and lower == value:
            return None

        corrected = lower if valid else value
        return {
            "original": email,
            "corrected": corrected,
            "is_valid": valid,
            "confidence": 0.9 if valid else 0.3,
            "source": "rule",
        }

    def _validate_phone(self, phone: str) -> Optional[Dict]:
        text = str(phone).strip()
        if text.lower() in UNIVERSAL_MISSING_TOKENS:
            return None
        ext_match = re.search(r"(?i)\s*(?:ext\.?|extension|x)\s*(\d{1,6})$", text)
        base = text[: ext_match.start()].strip() if ext_match else text
        digits = re.sub(r"\D", "", base)
        valid = 7 <= len(digits) <= 15 and bool(re.fullmatch(r"[0-9\s\-+()./]+", base))
        if valid:
            return None

        return {
            "original": phone,
            "is_valid": False,
            "confidence": 0.25,
            "source": "rule",
        }

    def _cache_key(self, field: str, value: str) -> str:
        normalized = str(value).strip().lower()
        digest = hashlib.sha256(f"{field}:{normalized}".encode("utf-8")).hexdigest()
        return digest

    def _compute_correction_success_rate(self) -> float:
        total_suggestions = 0
        successful = 0

        for item in self.suggestions:
            for field, corr in item.get("suggestions", {}).items():
                if not isinstance(corr, dict):
                    continue
                total_suggestions += 1
                if corr.get("corrected") or corr.get("normalized") or corr.get("standardized"):
                    successful += 1

        if total_suggestions == 0:
            return 0.0

        return round((successful / total_suggestions) * 100.0, 2)

    def _append_cross_field_mismatch_reviews(self, max_reviews: int = 500) -> None:
        """Flag unresolved email/domain/website mismatches for manual review without marking rows invalid."""
        vdf = self.validation_df
        if vdf.empty or ("domain" not in vdf.columns and "website" not in vdf.columns):
            return
        if "email" not in vdf.columns and "website" not in vdf.columns:
            return

        indices = vdf.index.tolist()
        emails = vdf["email"].tolist() if "email" in vdf.columns else [None] * len(vdf)
        domains = vdf["domain"].tolist() if "domain" in vdf.columns else [None] * len(vdf)
        websites = vdf["website"].tolist() if "website" in vdf.columns else [None] * len(vdf)
        added = 0

        for idx, email, domain, website in zip(indices, emails, domains, websites):
            if added >= max_reviews:
                break
            dom_host = ""
            if domain is not None and not (isinstance(domain, float) and math.isnan(domain)):
                dom_s = str(domain).strip().lower()
                if dom_s and dom_s not in UNIVERSAL_MISSING_TOKENS:
                    dom_host = re.sub(r"^https?://(www\.)?", "", dom_s).split("/")[0].strip(".")

            web_host = ""
            if website is not None and not (isinstance(website, float) and math.isnan(website)):
                web_s = str(website).strip().lower()
                if web_s and web_s not in UNIVERSAL_MISSING_TOKENS and "!" not in web_s:
                    web_host = re.sub(r"^https?://(www\.)?", "", web_s).split("/")[0].strip(".")

            em_host = ""
            if email is not None and not (isinstance(email, float) and math.isnan(email)):
                em_s = str(email).strip().lower()
                if "@" in em_s and "." in em_s.split("@")[-1]:
                    em_host = em_s.split("@")[-1].strip()

            if dom_host and em_host and em_host != dom_host:
                self.issues.append({
                    "row": int(idx),
                    "field": "email",
                    "original_value": email,
                    "value": email,
                    "status": "needs_review",
                    "severity": "MEDIUM",
                    "message": f"Email domain '{em_host}' mismatches company domain '{dom_host}'; review recommended",
                    "correction_available": False,
                    "correction_source": "none",
                    "issue": f"Email domain '{em_host}' mismatches company domain '{dom_host}'; review recommended",
                })
                added += 1
            elif dom_host and web_host and web_host != dom_host:
                self.issues.append({
                    "row": int(idx),
                    "field": "domain",
                    "original_value": domain,
                    "value": domain,
                    "status": "needs_review",
                    "severity": "MEDIUM",
                    "message": f"Domain '{dom_host}' mismatches website host '{web_host}'; review recommended",
                    "correction_available": False,
                    "correction_source": "none",
                    "issue": f"Domain '{dom_host}' mismatches website host '{web_host}'; review recommended",
                })
                added += 1

    def _compute_row_error_accounting(self) -> Dict[str, Any]:
        """Compute exact union-based row error counts so Clean Rows + Affected Rows == Total Rows."""
        total = len(self.df)
        if total == 0:
            return {
                "missing_cells": 0,
                "invalid_cells": 0,
                "missing_rows": set(),
                "invalid_rows": set(),
                "affected_rows": 0,
                "clean_rows": 0,
                "duplicate_rows": 0,
            }

        if self._universal_metrics is not None:
            missing_rows = {int(i) for i in self.validation_df.index[self._universal_metrics["missing_row_mask"]].tolist()}
            invalid_rows = {int(i) for i in self.validation_df.index[self._universal_metrics["invalid_row_mask"]].tolist()}
            affected_rows = {int(i) for i in self.validation_df.index[self._universal_metrics["affected_row_mask"]].tolist()}
            return {
                "missing_cells": int(self._universal_metrics["missing_cells"]),
                "invalid_cells": int(self._universal_metrics["invalid_cells"]),
                "missing_rows": missing_rows,
                "invalid_rows": invalid_rows,
                "affected_rows": len(affected_rows),
                "clean_rows": max(0, total - len(affected_rows)),
                "duplicate_rows": int(self._universal_metrics["duplicate_rows"]),
            }

        b2b_missing_pairs = set()
        b2b_invalid_pairs = set()
        b2b_missing_rows = set()
        b2b_invalid_rows = set()
        for iss in self.issues:
            row = iss.get("row")
            field = iss.get("field")
            status = iss.get("status")
            if row is None or field not in QUALITY_EXPECTED_FIELDS:
                continue
            r = int(row)
            if status == "missing":
                b2b_missing_pairs.add((r, field))
                b2b_missing_rows.add(r)
            elif status == "invalid":
                b2b_invalid_pairs.add((r, field))
                b2b_invalid_rows.add(r)

        extra_missing_cells = 0
        extra_invalid_cells = 0
        extra_missing_rows: set[int] = set(self._custom_missing_rows)
        extra_invalid_rows: set[int] = set(self._custom_invalid_rows)
        extra_dup_rows = 0

        if self._extra_universal_metrics is not None:
            extra_missing_cells = int(self._extra_universal_metrics["missing_cells"])
            extra_invalid_cells = int(self._extra_universal_metrics["invalid_cells"])
            extra_dup_rows = int(self._extra_universal_metrics["duplicate_rows"])
            extra_missing_rows |= {
                int(i) for i in self.validation_df.index[self._extra_universal_metrics["missing_row_mask"]].tolist()
            }
            extra_invalid_rows |= {
                int(i) for i in self.validation_df.index[self._extra_universal_metrics["invalid_row_mask"]].tolist()
            }

        all_missing_rows = b2b_missing_rows | extra_missing_rows
        all_invalid_rows = b2b_invalid_rows | extra_invalid_rows
        affected_set = all_missing_rows | all_invalid_rows

        return {
            "missing_cells": len(b2b_missing_pairs) + extra_missing_cells,
            "invalid_cells": len(b2b_invalid_pairs) + extra_invalid_cells,
            "missing_rows": all_missing_rows,
            "invalid_rows": all_invalid_rows,
            "affected_rows": len(affected_set),
            "clean_rows": max(0, total - len(affected_set)),
            "duplicate_rows": extra_dup_rows,
        }

    def _tabular_consistency_stats(self, df: pd.DataFrame, cols: List[Any]) -> tuple[int, int]:
        """Measure whitespace, casing drift, mixed date format, chronology, and rare typo violations."""
        checks = 0
        violations = 0
        chrono_map = _chronological_date_mask(df)
        target_col_set = {col for col in cols if col in df.columns}

        for col in cols:
            if col not in df.columns:
                continue
            series = df[col].dropna()
            if series.empty:
                continue
            texts = series.astype(str)
            stripped = texts.str.strip()
            non_empty = stripped[stripped != ""]
            if non_empty.empty:
                continue

            col_checked = False
            raw_non_empty = texts.loc[non_empty.index]
            ws_drift = int((raw_non_empty != non_empty).sum())
            if ws_drift > 0:
                violations += ws_drift
                col_checked = True

            distinct_raw = int(non_empty.nunique())
            if 2 <= distinct_raw <= 250:
                lowered = non_empty.str.lower()
                distinct_norm = int(lowered.nunique())
                if distinct_norm < distinct_raw:
                    modes = non_empty.groupby(lowered).agg(lambda s: s.value_counts().index[0])
                    canonical_series = lowered.map(modes)
                    violations += int((non_empty != canonical_series).sum())
                    col_checked = True

                # Rare categorical typos near dominant categories (e.g. 'Phne' vs 'Phone', 'Salss' vs 'Sales')
                if len(non_empty) >= 30:
                    norm_counts = lowered.value_counts()
                    min_dom = max(10, int(len(non_empty) * 0.005)) if len(norm_counts) <= 25 else max(6, int(len(non_empty) * 0.003))
                    dominant = [k for k, cnt in norm_counts.items() if cnt >= min_dom]
                    if dominant and (int(norm_counts.loc[dominant].sum()) / len(non_empty)) >= 0.80:
                        col_checked = True
                        for variant, cnt in norm_counts.items():
                            if cnt < min_dom and len(variant) >= 2:
                                max_dist = 2 if len(variant) >= 5 else 1
                                if any(
                                    variant != dom
                                    and abs(len(variant) - len(dom)) <= max_dist
                                    and Levenshtein.distance(variant, dom) <= max_dist
                                    for dom in dominant
                                ):
                                    violations += int(cnt)

            # Check full column for mixed date formats (ISO YYYY-MM-DD vs slash/US-dash variants)
            date_sample = non_empty.head(500)
            if date_sample.str.match(r"^(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})").any():
                iso_count = int(non_empty.str.match(r"^\d{4}-\d{1,2}-\d{1,2}$").sum())
                non_iso_date_count = int(
                    non_empty.str.match(r"^(?:\d{4}/\d{1,2}/\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})$").sum()
                )
                if iso_count > 0 or non_iso_date_count > 0:
                    col_checked = True
                    if iso_count > 0 and non_iso_date_count > 0:
                        violations += min(iso_count, non_iso_date_count)

            if col in chrono_map and col in target_col_set:
                col_checked = True
                violations += int(chrono_map[col].sum())

            if col_checked:
                checks += len(non_empty)

        return checks, violations

    def _calculate_quality_breakdown(self) -> Dict[str, Any]:
        validation_df = self.validation_df
        total_rows = len(validation_df)
        fields = [field for field in QUALITY_EXPECTED_FIELDS if field in validation_df.columns]

        if total_rows == 0:
            return {
                "completeness_score": 1.0,
                "validity_score": 1.0,
                "uniqueness_score": 1.0,
                "consistency_score": 1.0,
                "consistency_issues": 0,
                "quality_breakdown": {
                    "completeness": {"score": 1.0, "details": {"present_fields": 0, "expected_fields": 0}},
                    "validity": {"score": 1.0, "details": {"non_missing_values": 0, "valid_values": 0}},
                    "uniqueness": {"score": 1.0, "details": {"duplicate_rows": 0, "total_rows": total_rows}},
                    "consistency": {"score": 1.0, "details": {"checks": 0, "violations": 0}},
                },
            }

        # Universal evaluation across all columns when no B2B fields are matched
        if not fields:
            all_cols = list(validation_df.columns)
            total_cells = max(1, total_rows * len(all_cols))

            # 1. Completeness across all columns (blend cell-level and row-level completeness)
            if self._universal_metrics is not None:
                empty_count = self._universal_metrics["missing_cells"]
                missing_rows = self._universal_metrics.get("missing_rows", 0)
                invalid_count = self._universal_metrics["invalid_cells"]
                invalid_rows = self._universal_metrics.get("invalid_rows", 0)
            else:
                empty_count = 0
                missing_row_set = set()
                for col in all_cols:
                    series = validation_df[col]
                    miss_mask = series.isna() | series.astype(str).str.strip().str.lower().isin(
                        ["", "nan", "null", "none", "n/a", "undefined", "?", "???"]
                    )
                    empty_count += int(miss_mask.sum())
                    missing_row_set.update(validation_df.index[miss_mask].tolist())
                missing_rows = len(missing_row_set)
                invalid_issues = [iss for iss in self.issues if iss.get("status") in {"invalid", "needs_review"}]
                invalid_count = len(invalid_issues)
                invalid_rows = len({iss.get("row") for iss in invalid_issues if iss.get("row") is not None})

            cell_completeness = max(0.0, min(1.0, 1.0 - (empty_count / total_cells)))
            row_completeness = max(0.0, min(1.0, 1.0 - (missing_rows / max(1, total_rows))))
            completeness_score = 0.5 * cell_completeness + 0.5 * row_completeness

            # 2. Validity across non-missing cells blended with row pass rate
            non_missing_cells = max(1, total_cells - empty_count)
            cell_validity = max(0.0, min(1.0, 1.0 - (invalid_count / non_missing_cells)))
            row_validity = 1.0 if invalid_count == 0 and invalid_rows == 0 else max(
                0.0, min(1.0, 1.0 - (invalid_rows / max(1, total_rows)))
            )
            validity_score = 0.5 * cell_validity + 0.5 * row_validity

            # 3. Uniqueness
            duplicate_rows_count = int(validation_df.duplicated(keep=False).sum())
            uniqueness_score = max(0.0, min(1.0, 1.0 - (duplicate_rows_count / max(1, total_rows))))

            # 4. Real universal consistency (casing/whitespace drift + date format drift + typos)
            checks, violations = self._tabular_consistency_stats(validation_df, all_cols)

            consistency_score = 1.0 if checks == 0 else max(0.0, 1.0 - (violations / checks))
            self._last_consistency_violations = violations

            return {
                "completeness_score": round(completeness_score, 4),
                "validity_score": round(validity_score, 4),
                "uniqueness_score": round(uniqueness_score, 4),
                "consistency_score": round(consistency_score, 4),
                "consistency_issues": violations,
                "quality_breakdown": {
                    "completeness": {
                        "score": round(completeness_score, 4),
                        "details": {
                            "present_values": total_cells - empty_count,
                            "expected_values": total_cells,
                            "expected_fields": all_cols,
                        },
                    },
                    "validity": {
                        "score": round(validity_score, 4),
                        "details": {
                            "valid_values": non_missing_cells - invalid_count,
                            "non_missing_values": non_missing_cells,
                        },
                    },
                    "uniqueness": {
                        "score": round(uniqueness_score, 4),
                        "details": {
                            "duplicate_rows": duplicate_rows_count,
                            "total_rows": total_rows,
                        },
                    },
                    "consistency": {
                        "score": round(consistency_score, 4),
                        "details": {"checks": total_rows, "violations": violations},
                    },
                },
            }

        row_accounting = self._compute_row_error_accounting()
        b2b_missing_rows = set()
        b2b_invalid_rows = set()
        for iss in self.issues:
            r = iss.get("row")
            f = iss.get("field")
            st = iss.get("status")
            if r is None or f not in QUALITY_EXPECTED_FIELDS:
                continue
            if st == "missing":
                b2b_missing_rows.add(int(r))
            elif st == "invalid":
                b2b_invalid_rows.add(int(r))

        completeness_present = 0
        for field in fields:
            col_vals = validation_df[field]
            # Vectorized check for non-missing B2B cells
            str_vals = col_vals.astype(str).str.strip().str.lower()
            miss_mask = col_vals.isna() | str_vals.isin({"", "nan", "null", "none", "n/a", "na", "tbd", "unknown", "nil", "missing", "not available", "-", "--"})
            completeness_present += int((~miss_mask).sum())

        completeness_denominator = max(1, total_rows * len(fields))
        if self._extra_universal_metrics is not None and self._extra_columns:
            extra_total_cells = total_rows * len(self._extra_columns)
            extra_present = max(0, extra_total_cells - self._extra_universal_metrics["missing_cells"])
            completeness_present += extra_present
            completeness_denominator += extra_total_cells
            cell_completeness = completeness_present / completeness_denominator
            combined_missing_rows = len(row_accounting["missing_rows"])
            row_completeness = max(0.0, 1.0 - (combined_missing_rows / max(1, total_rows)))
            completeness_score = 0.5 * cell_completeness + 0.5 * row_completeness
        else:
            completeness_score = completeness_present / completeness_denominator

        invalid_b2b_pairs = {
            (int(issue["row"]), issue["field"])
            for issue in self.issues
            if issue.get("row") is not None
            and issue.get("field") in QUALITY_EXPECTED_FIELDS
            and issue.get("status") == "invalid"
        }
        non_missing = 0
        for field in fields:
            col_vals = validation_df[field]
            str_vals = col_vals.astype(str).str.strip().str.lower()
            miss_mask = col_vals.isna() | str_vals.isin({"", "nan", "null", "none", "n/a", "na", "tbd", "unknown", "nil", "missing", "not available", "-", "--"})
            non_missing += int((~miss_mask).sum())
        valid_count = max(0, non_missing - len(invalid_b2b_pairs))

        if self._extra_universal_metrics is not None and self._extra_columns:
            extra_total_cells = total_rows * len(self._extra_columns)
            extra_non_missing = max(0, extra_total_cells - self._extra_universal_metrics["missing_cells"])
            extra_valid = max(0, extra_non_missing - self._extra_universal_metrics["invalid_cells"])
            non_missing += extra_non_missing
            valid_count += extra_valid
            cell_validity = 1.0 if non_missing == 0 else valid_count / non_missing
            combined_invalid_rows = len(row_accounting["invalid_rows"])
            row_validity = 1.0 if (non_missing == 0 or (valid_count == non_missing and combined_invalid_rows == 0)) else max(
                0.0, 1.0 - (combined_invalid_rows / max(1, total_rows))
            )
            validity_score = 0.5 * cell_validity + 0.5 * row_validity
        else:
            validity_score = 1.0 if non_missing == 0 else valid_count / non_missing

        duplicate_rows = set()
        for pair in self.duplicates:
            if pair.get("classification") == "review":
                continue
            if pair.get("row_1") is not None:
                duplicate_rows.add(int(pair.get("row_1")))
            if pair.get("row_2") is not None:
                duplicate_rows.add(int(pair.get("row_2")))
        if total_rows > 1 and not any(f in validation_df.columns for f in ("company", "email", "phone", "domain", "website")):
            real_cols = fields + self._extra_columns
            if real_cols:
                exact_dup_mask = validation_df[real_cols].duplicated(keep=False)
                for dup_idx in validation_df.index[exact_dup_mask].tolist():
                    duplicate_rows.add(int(dup_idx))
        uniqueness_score = 1.0 if total_rows == 0 else max(0.0, 1.0 - (len(duplicate_rows) / total_rows))

        checks = 0
        violations = 0
        if "domain" in validation_df.columns or ("email" in validation_df.columns and "website" in validation_df.columns):
            emails = validation_df["email"].tolist() if "email" in validation_df.columns else [None] * total_rows
            domains = validation_df["domain"].tolist() if "domain" in validation_df.columns else [None] * total_rows
            websites = validation_df["website"].tolist() if "website" in validation_df.columns else [None] * total_rows
            companies = validation_df["company"].tolist() if "company" in validation_df.columns else [None] * total_rows

            for email, domain, website, company in zip(emails, domains, websites, companies):
                has_domain = bool(domain and not (isinstance(domain, float) and math.isnan(domain)))
                normalized_domain = (
                    re.sub(r"^https?://(www\.)?", "", str(domain).lower()).strip("/")
                    if has_domain
                    else ""
                )
                normalized_domain_host = normalized_domain.split("/")[0] if normalized_domain else ""

                if has_domain and email and not (isinstance(email, float) and math.isnan(email)):
                    email_str = str(email)
                    email_domain = email_str.split("@")[-1].lower().strip() if "@" in email_str else ""
                    if email_domain and normalized_domain_host and email_domain != normalized_domain_host:
                        violations += 1
                    checks += 1

                if website and not (isinstance(website, float) and math.isnan(website)):
                    normalized_website = re.sub(r"^https?://(www\.)?", "", str(website).lower()).strip("/")
                    normalized_website_host = normalized_website.split("/")[0]
                    if has_domain:
                        if normalized_website_host and normalized_domain_host and normalized_website_host != normalized_domain_host:
                            violations += 1
                        checks += 1
                    elif email and not (isinstance(email, float) and math.isnan(email)) and "@" in str(email):
                        email_domain = str(email).split("@")[-1].lower().strip()
                        if email_domain and normalized_website_host and email_domain != normalized_website_host:
                            violations += 1
                        checks += 1

                if has_domain and company and not (isinstance(company, float) and math.isnan(company)):
                    # Compare normalized alpha brand root (ignoring legal suffixes & numeric domain IDs)
                    company_norm = re.sub(
                        r"\b(inc|incorporated|ltd|limited|llc|corp|corporation|co|company|pvt|pte|gmbh|ag|plc|llp|private|group|holdings|partners)\b",
                        "",
                        str(company).lower(),
                    )
                    company_alpha = re.sub(r"[^a-z]", "", company_norm)
                    domain_root = normalized_domain_host.split(".")[0]
                    domain_alpha = re.sub(r"[^a-z]", "", domain_root)
                    if (
                        company_alpha
                        and domain_alpha
                        and len(company_alpha) > 3
                        and len(domain_alpha) > 3
                        and domain_alpha not in {"www", "support", "mail", "help", "login"}
                    ):
                        if domain_alpha not in company_alpha and company_alpha not in domain_alpha:
                            violations += 1
                        checks += 1

        if self._extra_columns:
            extra_checks, extra_violations = self._tabular_consistency_stats(validation_df, self._extra_columns)
            checks += extra_checks
            violations += extra_violations

        consistency_score = 1.0 if checks == 0 else max(0.0, 1.0 - (violations / checks))
        self._last_consistency_violations = violations

        overall_score = round(
            100.0 * (
                QUALITY_SCORE_WEIGHTS["completeness"] * completeness_score
                + QUALITY_SCORE_WEIGHTS["validity"] * validity_score
                + QUALITY_SCORE_WEIGHTS["uniqueness"] * uniqueness_score
                + QUALITY_SCORE_WEIGHTS["consistency"] * consistency_score
            ),
            2,
        )

        return {
            "completeness_score": round(completeness_score, 4),
            "validity_score": round(validity_score, 4),
            "uniqueness_score": round(uniqueness_score, 4),
            "consistency_score": round(consistency_score, 4),
            "consistency_issues": violations,
            "quality_breakdown": {
                "completeness": {
                    "score": round(completeness_score, 4),
                    "details": {
                        "present_values": completeness_present,
                        "expected_values": completeness_denominator,
                        "expected_fields": fields,
                    },
                },
                "validity": {
                    "score": round(validity_score, 4),
                    "details": {
                        "non_missing_values": non_missing,
                        "valid_values": valid_count,
                        "expected_fields": fields,
                    },
                },
                "uniqueness": {
                    "score": round(uniqueness_score, 4),
                    "details": {
                        "duplicate_rows": len(duplicate_rows),
                        "duplicate_pairs": len(self.duplicates),
                        "total_rows": total_rows,
                    },
                },
                "consistency": {
                    "score": round(consistency_score, 4),
                    "details": {
                        "checks": checks,
                        "violations": violations,
                    },
                },
            },
        }

    def _calculate_metrics(self) -> Dict:
        total = len(self.df)
        summary = summarize_validation_issues(self.validation_df, self.issues)
        row_accounting = self._compute_row_error_accounting()
        affected = row_accounting["affected_rows"]
        clean = row_accounting["clean_rows"]
        missing_fields_count = row_accounting["missing_cells"]
        invalid_fields_count = row_accounting["invalid_cells"]
        summary["affected_rows"] = affected
        summary["valid_rows"] = clean
        summary["missing_field_count"] = missing_fields_count
        summary["missing_fields"] = missing_fields_count
        summary["invalid_field_count"] = invalid_fields_count
        summary["invalid_fields"] = invalid_fields_count
        if row_accounting["duplicate_rows"] > 0:
            summary["duplicate_rows"] = row_accounting["duplicate_rows"]

        high = sum(1 for i in self.issues if str(i.get("severity", "")).upper() == "HIGH")
        med = sum(1 for i in self.issues if str(i.get("severity", "")).upper() == "MEDIUM")
        low = sum(1 for i in self.issues if str(i.get("severity", "")).upper() == "LOW")

        duplicate_rows = set()
        for pair in self.duplicates:
            if pair.get("classification") == "review":
                continue
            if pair.get("row_1") is not None:
                duplicate_rows.add(int(pair.get("row_1")))
            if pair.get("row_2") is not None:
                duplicate_rows.add(int(pair.get("row_2")))

        dup_row_count = self._universal_metrics["duplicate_rows"] if self._universal_metrics is not None else len(duplicate_rows)

        return {
            "total_rows": total,
            "clean_rows": clean,
            "affected_rows": summary["affected_rows"],
            "total_issue_count": len(self.issues),
            "rows_with_issues": summary["affected_rows"],
            "high_priority_issues": high,
            "medium_priority_issues": med,
            "low_priority_issues": low,
            "duplicate_rows": dup_row_count,
            "duplicate_pairs": len(self.duplicates),
            "consistency_violations": self._last_consistency_violations,
            "suggestions_count": len(self.suggestions),
            "missing_fields": missing_fields_count,
            "invalid_fields": invalid_fields_count,
            "corrected_fields": summary["corrected_field_count"],
            "review_required_fields": summary["review_required_count"],
            "valid_fields": summary["valid_rows"],
            "validation_summary": summary,
            "issue_accounting": summary,
        }

    def apply_corrections(self, accepted: List[Dict]) -> pd.DataFrame:
        df = self.df.copy()

        for item in accepted:
            row = item.get("row")
            if not isinstance(row, int) or row not in df.index:
                continue

            for field, corr in item.get("suggestions", {}).items():
                if not isinstance(corr, dict):
                    continue
                if corr.get("applies_to_cell") is False:
                    continue

                target_col = None
                if field in df.columns:
                    target_col = field
                elif isinstance(corr.get("source_column"), str) and corr.get("source_column") in df.columns:
                    target_col = corr["source_column"]
                elif field in self.canonical_to_source and self.canonical_to_source[field] in df.columns:
                    target_col = self.canonical_to_source[field]

                if not target_col:
                    continue

                value = (
                    corr.get("corrected")
                    or corr.get("normalized")
                    or corr.get("standardized")
                )
                if value is not None:
                    if isinstance(value, str) and value.startswith("Auto-heal ") and row == 0 and str(corr.get("original", "")).startswith("Column '"):
                        continue
                    df.at[row, target_col] = value

        return df
