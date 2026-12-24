"""
Standalone Backend Server for Data Guardian AI
Run with: python backend_server.py
"""

import json
import logging
import math
import warnings
from io import BytesIO
from typing import Any, Dict, List, Optional

import pandas as pd
import uvicorn
from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

# -----------------------------
# Logging
# -----------------------------
logging.basicConfig(level=logging.INFO)

# -----------------------------
# Suppress pandas warnings
# -----------------------------
warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)
warnings.filterwarnings("ignore", category=FutureWarning)

# -----------------------------
# Import project modules
# -----------------------------
from app.validator import validate_rows
from app.cleaner import clean_dataframe_full
from app.deduplicator import find_duplicates
from app.ai_cleaner import call_llama
from app.data_quality_agent import DataQualityAgent
from app.data_profiler import profile_dataframe
from app.schema_canonicalizer import promote_suggested_mapping
from app.schema_mapping import confirmed_mapping, suggested_mapping, validate_mapping
from app.pdf_report import build_export_filename, generate_quality_pdf_report

# -----------------------------
# FastAPI App
# -----------------------------
app = FastAPI(title="Data Guardian AI API", version="1.0.0")

# -----------------------------
# CORS
# -----------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

# -----------------------------
# Global state (always CLEAN)
# -----------------------------
GLOBAL_DF: Optional[pd.DataFrame] = None
GLOBAL_RAW_DF: Optional[pd.DataFrame] = None
GLOBAL_LAST_ANALYSIS: Optional[Dict[str, Any]] = None
GLOBAL_BASELINE_ANALYSIS: Optional[Dict[str, Any]] = None
GLOBAL_CLEAN_SUMMARY: Optional[Dict[str, Any]] = None
GLOBAL_CLEAN_CHANGE_LOG: List[Dict[str, Any]] = []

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

# -----------------------------
# Utility: Clean DataFrame ONCE
# -----------------------------
def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = df.columns.astype(str).str.lower().str.strip()
    df = df.replace([pd.NA, pd.NaT], None)
    df = df.where(pd.notnull(df), None)
    return df

# -----------------------------
# Request Models
# -----------------------------
class ChatRequest(BaseModel):
    question: str

class ExportRequest(BaseModel):
    accepted_suggestions: Optional[List[Dict]] = None
    format: str = "csv"
    dataset_name: Optional[str] = None

class SchemaConfirmRequest(BaseModel):
    mapping: Dict[str, Optional[str]]
    partial: bool = False


class CustomRulesRequest(BaseModel):
    rules: List[Dict[str, Any]] = []


class CleanDatasetRequest(BaseModel):
    normalize_text: bool = True
    standardize_types: bool = True
    standardize_b2b: bool = True
    deduplicate: bool = True
    fix_chronology: bool = False
    impute_missing: bool = False
    clip_outliers: bool = False
    drop_unfixable_rows: bool = False

# -----------------------------
# Health
# -----------------------------
@app.get("/")
def root():
    return {
        "status": "running",
        "message": "Data Guardian AI Backend Server",
        "version": "1.0.0",
    }

@app.get("/health")
def health_check():
    from app.ai_cleaner import get_llm_status
    return {
        "status": "healthy",
        "llm": get_llm_status(),
    }

def _resolve_effective_mapping(mapping: Dict[str, Any]) -> Dict[str, Any]:
    """Return manually confirmed fields when present, or auto-promote high-confidence suggestions."""
    has_manual = any(
        isinstance(entry, dict) and entry.get("status") in {"confirmed", "rejected"}
        for entry in (mapping or {}).values()
    )
    if has_manual:
        return {
            field: entry
            for field, entry in mapping.items()
            if isinstance(entry, dict) and entry.get("status") == "confirmed"
        }
    return promote_suggested_mapping(mapping or {}, min_confidence=0.85)


# -----------------------------
# Analysis Pipeline Helper
# -----------------------------
def process_dataframe_analysis(df: pd.DataFrame, dataset_name: Optional[str] = None) -> Dict[str, Any]:
    global GLOBAL_DF, GLOBAL_RAW_DF, GLOBAL_LAST_ANALYSIS, GLOBAL_BASELINE_ANALYSIS, GLOBAL_CLEAN_SUMMARY, GLOBAL_CLEAN_CHANGE_LOG
    df = clean_dataframe(df)
    if dataset_name:
        df.attrs["dataset_name"] = dataset_name
    GLOBAL_DF = df
    GLOBAL_RAW_DF = df.copy()
    GLOBAL_CLEAN_SUMMARY = None
    GLOBAL_CLEAN_CHANGE_LOG = []

    profile = profile_dataframe(df)
    schema_mapping = suggested_mapping(profile)
    effective_mapping = promote_suggested_mapping(schema_mapping, min_confidence=0.85)

    agent = DataQualityAgent(df, confirmed_schema_mapping=effective_mapping)
    analysis_result = agent.analyze()
    df.attrs["schema_mapping"] = schema_mapping
    analysis_result["profile"]["mapping"] = schema_mapping

    sample_data = df.head(100).to_dict(orient="records")
    validation_summary = analysis_result.get("validation_summary", {}) or {}

    MAX_UI_ITEMS = 5000
    all_issues = analysis_result["issues"] or []
    all_duplicates = analysis_result["duplicates"] or []
    all_suggestions = analysis_result["suggestions"] or []

    response = {
        "rows": analysis_result["metrics"]["total_rows"],
        "score": analysis_result["metrics"]["quality_score"],
        "quality_score": analysis_result["quality_score"],
        "completeness_score": analysis_result["completeness_score"],
        "validity_score": analysis_result["validity_score"],
        "uniqueness_score": analysis_result["uniqueness_score"],
        "consistency_score": analysis_result["consistency_score"],
        "quality_breakdown": analysis_result["quality_breakdown"],
        "profile": analysis_result["profile"],
        "schema_mapping": schema_mapping,
        "validation_summary": validation_summary,
        "issue_accounting": validation_summary,
        "risk_summary": {
            "high": analysis_result["metrics"]["high_priority_issues"],
            "medium": analysis_result["metrics"]["medium_priority_issues"],
            "low": analysis_result["metrics"]["low_priority_issues"],
            "clean": analysis_result["metrics"]["clean_rows"],
            "valid_rows": validation_summary.get("valid_rows", 0),
            "affected_rows": validation_summary.get("affected_rows", 0),
            "issue_count": validation_summary.get("issue_count", 0),
        },
        "issues": all_issues[:MAX_UI_ITEMS],
        "duplicates": all_duplicates[:MAX_UI_ITEMS],
        "suggestions": all_suggestions[:MAX_UI_ITEMS],
        "total_issues_count": len(all_issues),
        "total_duplicates_count": len(all_duplicates),
        "total_suggestions_count": len(all_suggestions),
        "metrics": analysis_result["metrics"],
        "sample_data": sample_data,
        "dataset_name": dataset_name or df.attrs.get("dataset_name"),
        "is_cleaned": False,
        "cleaning_summary": None,
    }
    safe_response = json_safe(response)
    GLOBAL_LAST_ANALYSIS = safe_response
    GLOBAL_BASELINE_ANALYSIS = safe_response
    return safe_response


MAX_UPLOAD_SIZE_MB = 500
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024


def _parse_json_bytes_to_dataframe(contents: bytes) -> pd.DataFrame:
    """Parse JSON records, wrapped {data/records: [...]}, or NDJSON into a DataFrame."""
    text = contents.decode("utf-8-sig").strip()
    if not text:
        return pd.DataFrame()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return pd.read_json(BytesIO(contents), lines=True)

    if isinstance(payload, list):
        return pd.DataFrame(payload)
    if isinstance(payload, dict):
        for key in ("records", "data", "rows", "items"):
            if isinstance(payload.get(key), list):
                return pd.DataFrame(payload[key])
        return pd.DataFrame([payload])
    raise ValueError("Unsupported JSON structure")


# -----------------------------
# Analyze Endpoint
# -----------------------------
@app.post("/analyze")
async def analyze(file: UploadFile = File(...)):
    try:
        filename = (file.filename or "").lower()
        if not filename.endswith((".csv", ".xlsx", ".xls", ".json")):
            return JSONResponse(
                status_code=400,
                content={"error": "Unsupported file format"},
            )

        file_size = getattr(file, "size", None)
        if file_size is not None and file_size > MAX_UPLOAD_SIZE_BYTES:
            return JSONResponse(
                status_code=413,
                content={"error": f"File exceeds the maximum allowed upload size of {MAX_UPLOAD_SIZE_MB} MB."},
            )

        chunks: List[bytes] = []
        total_read = 0
        chunk_size = 1024 * 1024
        try:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                total_read += len(chunk)
                if total_read > MAX_UPLOAD_SIZE_BYTES:
                    return JSONResponse(
                        status_code=413,
                        content={"error": f"File exceeds the maximum allowed upload size of {MAX_UPLOAD_SIZE_MB} MB."},
                    )
                chunks.append(chunk)
            contents = b"".join(chunks)
        except TypeError:
            contents = await file.read()
            if len(contents) > MAX_UPLOAD_SIZE_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"error": f"File exceeds the maximum allowed upload size of {MAX_UPLOAD_SIZE_MB} MB."},
                )

        def _parse_and_analyze() -> Dict[str, Any]:
            file_obj = BytesIO(contents)
            if filename.endswith(".csv"):
                df = pd.read_csv(file_obj, low_memory=False)
            elif filename.endswith(".json"):
                df = _parse_json_bytes_to_dataframe(contents)
            elif filename.endswith((".xlsx", ".xls")):
                df = pd.read_excel(file_obj)
            else:
                raise ValueError("Unsupported file format")
            return process_dataframe_analysis(df, dataset_name=file.filename)

        return await run_in_threadpool(_parse_and_analyze)

    except Exception as e:
        logging.exception("Analyze failed")
        return JSONResponse(
            status_code=500,
            content={"error": "Failed to analyze file"},
        )


# -----------------------------
# Load Sample Dataset Endpoint
# -----------------------------
@app.get("/load-sample/{sample_name}")
async def load_sample(sample_name: str):
    import os
    sample_files = {
        "crm": "business_crm_messy.csv",
        "business_crm": "business_crm_messy.csv",
        "sales": "sales_leads_messy.csv",
        "sales_leads": "sales_leads_messy.csv",
        "vendor": "supplier_vendor_messy.csv",
        "supplier_vendor": "supplier_vendor_messy.csv",
    }
    target = sample_files.get(sample_name.lower())
    if not target or not os.path.exists(target):
        return JSONResponse(status_code=404, content={"error": f"Sample dataset '{sample_name}' not found"})

    try:
        df = pd.read_csv(target)
        result = process_dataframe_analysis(df, dataset_name=target)
        result["sample_name"] = target
        return result
    except Exception as exc:
        logging.exception("Load sample failed")
        return JSONResponse(status_code=500, content={"error": str(exc)})

# -----------------------------
# Schema Mapping Endpoints
# -----------------------------
@app.get("/schema")
async def get_schema_mapping():
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})

    mapping = GLOBAL_DF.attrs.get("schema_mapping")
    if mapping is None:
        profile = profile_dataframe(GLOBAL_DF)
        mapping = suggested_mapping(profile)
        GLOBAL_DF.attrs["schema_mapping"] = mapping
    return json_safe({"mapping": mapping})


@app.post("/schema/confirm")
async def confirm_schema_mapping(request: SchemaConfirmRequest):
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})

    profile = profile_dataframe(GLOBAL_DF)
    previous = GLOBAL_DF.attrs.get("schema_mapping") or suggested_mapping(profile)
    mapping_input = dict(request.mapping)
    if request.partial:
        merged = {
            field: (previous.get(field) or {}).get("source_column")
            for field in previous
        }
        merged.update(mapping_input)
        validate_input = merged
        partial_fields = set(mapping_input.keys())
    else:
        validate_input = mapping_input
        partial_fields = None

    try:
        normalized, warnings = validate_mapping(validate_input, profile)
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"success": False, "error": str(exc)})

    mapping = confirmed_mapping(normalized, profile, previous, partial_fields=partial_fields)
    GLOBAL_DF.attrs["schema_mapping"] = mapping
    if isinstance(GLOBAL_LAST_ANALYSIS, dict):
        GLOBAL_LAST_ANALYSIS["schema_mapping"] = json_safe(mapping)
        if isinstance(GLOBAL_LAST_ANALYSIS.get("profile"), dict):
            GLOBAL_LAST_ANALYSIS["profile"]["mapping"] = json_safe(mapping)
    return json_safe({"success": True, "confirmed_mapping": mapping, "warnings": warnings})


def _run_active_revalidation(effective_mapping: Dict[str, Any]) -> Dict[str, Any]:
    """Re-run analysis on GLOBAL_DF with the provided schema mapping and saved custom rules."""
    global GLOBAL_LAST_ANALYSIS
    mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
    custom_rules = GLOBAL_DF.attrs.get("custom_rules") or []
    agent = DataQualityAgent(
        GLOBAL_DF,
        confirmed_schema_mapping=effective_mapping,
        custom_rules=custom_rules,
    )
    analysis_result = agent.analyze()
    analysis_result["profile"]["mapping"] = mapping
    validation_summary = analysis_result.get("validation_summary", {}) or {}
    MAX_UI_ITEMS = 5000
    all_issues = analysis_result["issues"] or []
    all_duplicates = analysis_result["duplicates"] or []
    all_suggestions = analysis_result["suggestions"] or []
    response = {
        "rows": analysis_result["metrics"]["total_rows"],
        "score": analysis_result["metrics"]["quality_score"],
        "quality_score": analysis_result["quality_score"],
        "completeness_score": analysis_result["completeness_score"],
        "validity_score": analysis_result["validity_score"],
        "uniqueness_score": analysis_result["uniqueness_score"],
        "consistency_score": analysis_result["consistency_score"],
        "quality_breakdown": analysis_result["quality_breakdown"],
        "profile": analysis_result["profile"],
        "schema_mapping": mapping,
        "schema_canonicalization_warnings": analysis_result.get("schema_canonicalization_warnings", []),
        "validation_summary": validation_summary,
        "issue_accounting": validation_summary,
        "risk_summary": {
            "high": analysis_result["metrics"]["high_priority_issues"],
            "medium": analysis_result["metrics"]["medium_priority_issues"],
            "low": analysis_result["metrics"]["low_priority_issues"],
            "clean": analysis_result["metrics"]["clean_rows"],
            "valid_rows": validation_summary.get("valid_rows", 0),
            "affected_rows": validation_summary.get("affected_rows", 0),
            "issue_count": validation_summary.get("issue_count", 0),
        },
        "issues": all_issues[:MAX_UI_ITEMS],
        "duplicates": all_duplicates[:MAX_UI_ITEMS],
        "suggestions": all_suggestions[:MAX_UI_ITEMS],
        "total_issues_count": len(all_issues),
        "total_duplicates_count": len(all_duplicates),
        "total_suggestions_count": len(all_suggestions),
        "metrics": analysis_result["metrics"],
        "sample_data": GLOBAL_DF.head(100).to_dict(orient="records"),
        "dataset_name": GLOBAL_DF.attrs.get("dataset_name"),
        "custom_rules": custom_rules,
        "is_cleaned": GLOBAL_CLEAN_SUMMARY is not None,
        "cleaning_summary": GLOBAL_CLEAN_SUMMARY,
    }
    safe_response = json_safe(response)
    GLOBAL_LAST_ANALYSIS = safe_response
    return safe_response


@app.post("/schema/revalidate")
async def revalidate_with_schema_mapping():
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})

    mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
    confirmed = {
        field: entry
        for field, entry in mapping.items()
        if isinstance(entry, dict) and entry.get("status") == "confirmed"
    }
    return await run_in_threadpool(_run_active_revalidation, confirmed)


@app.get("/validation/rules")
async def get_custom_validation_rules():
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})
    return json_safe({"rules": GLOBAL_DF.attrs.get("custom_rules") or []})


@app.post("/validation/rules")
async def apply_custom_validation_rules(request: CustomRulesRequest):
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})

    GLOBAL_DF.attrs["custom_rules"] = [rule for rule in request.rules if isinstance(rule, dict)]
    mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
    effective = _resolve_effective_mapping(mapping)
    return await run_in_threadpool(_run_active_revalidation, effective)


def _run_full_clean_and_revalidate(options: Dict[str, Any]) -> Dict[str, Any]:
    """Run vectorized full-dataset cleaning from GLOBAL_RAW_DF and re-score with before/after diff."""
    global GLOBAL_DF, GLOBAL_CLEAN_SUMMARY, GLOBAL_LAST_ANALYSIS, GLOBAL_CLEAN_CHANGE_LOG
    base_df = GLOBAL_RAW_DF.copy() if GLOBAL_RAW_DF is not None else GLOBAL_DF.copy()
    attrs_snapshot = dict(GLOBAL_DF.attrs)
    mapping = attrs_snapshot.get("schema_mapping") or {}
    effective = _resolve_effective_mapping(mapping)

    cleaned_df, clean_summary = clean_dataframe_full(
        base_df,
        confirmed_schema_mapping=effective,
        options=options,
    )
    cleaned_df.attrs.update(attrs_snapshot)
    GLOBAL_DF = cleaned_df
    GLOBAL_CLEAN_CHANGE_LOG = list(clean_summary.pop("change_log", []) or [])
    manual_reviews = list(clean_summary.pop("manual_review_items", []) or [])
    clean_summary["change_log_preview"] = GLOBAL_CLEAN_CHANGE_LOG[:250]
    clean_summary["manual_review_preview"] = manual_reviews[:200]

    baseline = GLOBAL_BASELINE_ANALYSIS or GLOBAL_LAST_ANALYSIS or {}
    baseline_score = float(baseline.get("quality_score") or baseline.get("score") or 0.0)
    baseline_affected = int((baseline.get("risk_summary") or {}).get("affected_rows", 0))

    GLOBAL_CLEAN_SUMMARY = clean_summary
    result = _run_active_revalidation(effective)

    new_score = float(result.get("quality_score") or result.get("score") or 0.0)
    new_affected = int((result.get("risk_summary") or {}).get("affected_rows", 0))
    clean_summary["score_before"] = round(baseline_score, 2)
    clean_summary["score_after"] = round(new_score, 2)
    clean_summary["score_delta"] = round(new_score - baseline_score, 2)
    clean_summary["affected_rows_before"] = baseline_affected
    clean_summary["affected_rows_after"] = new_affected
    GLOBAL_CLEAN_SUMMARY = json_safe(clean_summary)
    result["cleaning_summary"] = GLOBAL_CLEAN_SUMMARY
    result["is_cleaned"] = True
    GLOBAL_LAST_ANALYSIS = result
    return result


@app.post("/clean")
async def clean_active_dataset(request: CleanDatasetRequest):
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})
    return await run_in_threadpool(_run_full_clean_and_revalidate, request.model_dump())


@app.get("/clean/changelog")
async def get_clean_changelog(offset: int = 0, limit: int = 1000):
    if GLOBAL_DF is None:
        return JSONResponse(status_code=400, content={"error": "No data uploaded"})
    safe_offset = max(0, offset)
    safe_limit = max(1, min(10000, limit))
    return json_safe({
        "total": len(GLOBAL_CLEAN_CHANGE_LOG),
        "offset": safe_offset,
        "limit": safe_limit,
        "change_log": GLOBAL_CLEAN_CHANGE_LOG[safe_offset : safe_offset + safe_limit],
    })


def _reset_to_raw_dataset() -> Dict[str, Any]:
    global GLOBAL_DF, GLOBAL_CLEAN_SUMMARY, GLOBAL_CLEAN_CHANGE_LOG
    attrs_snapshot = dict(GLOBAL_DF.attrs)
    GLOBAL_DF = GLOBAL_RAW_DF.copy()
    GLOBAL_DF.attrs.update(attrs_snapshot)
    GLOBAL_CLEAN_SUMMARY = None
    GLOBAL_CLEAN_CHANGE_LOG = []
    mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
    effective = _resolve_effective_mapping(mapping)
    return _run_active_revalidation(effective)


@app.post("/clean/reset")
async def reset_active_dataset():
    if GLOBAL_DF is None or GLOBAL_RAW_DF is None:
        return JSONResponse(status_code=400, content={"error": "No original dataset available to reset"})
    return await run_in_threadpool(_reset_to_raw_dataset)

# -----------------------------
# Chat Endpoint
# -----------------------------
@app.post("/chat")
async def chat_with_data(request: ChatRequest):
    if GLOBAL_DF is None:
        return {"answer": "Upload a dataset first."}

    df = GLOBAL_DF
    q = request.question.lower()

    try:
        if "duplicate" in q:
            dups = find_duplicates(df)
            return {"answer": f"Found {len(dups)} duplicate pairs."}

        if "row" in q:
            return {"answer": f"Dataset has {len(df)} rows."}

        if "column" in q:
            return {"answer": f"Columns: {', '.join(df.columns)}"}

        # LLM fallback
        sample_md = df.head(3).fillna("").to_markdown(index=False)

        prompt = f"""
Rows: {len(df)}
Columns: {', '.join(df.columns)}

Sample:
{sample_md}

Question: {request.question}
"""

        answer = call_llama(prompt)
        return {"answer": str(answer)}

    except Exception:
        logging.exception("Chat failed")
        return {"answer": "Unable to answer that question."}

# -----------------------------
# Export Endpoint
# -----------------------------
@app.post("/export")
async def export_data(request: ExportRequest):
    if GLOBAL_DF is None:
        return JSONResponse(
            status_code=400,
            content={"error": "No data uploaded"},
        )

    df = GLOBAL_DF.copy()
    applied_count = 0

    if request.accepted_suggestions:
        schema_mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
        effective_mapping = _resolve_effective_mapping(schema_mapping)
        agent = DataQualityAgent(df, confirmed_schema_mapping=effective_mapping)
        df = agent.apply_corrections(request.accepted_suggestions)
        applied_count = sum(
            len(item.get("suggestions") or {})
            for item in request.accepted_suggestions
            if isinstance(item, dict)
        )

    dataset_label = request.dataset_name or GLOBAL_DF.attrs.get("dataset_name") or "dataset"
    fmt = request.format.lower().strip()
    download_name = build_export_filename(dataset_label, fmt)

    if fmt == "pdf":
        analysis_snapshot = GLOBAL_LAST_ANALYSIS
        if analysis_snapshot is None:
            schema_mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
            effective_mapping = _resolve_effective_mapping(schema_mapping)
            analysis_snapshot = DataQualityAgent(df, confirmed_schema_mapping=effective_mapping).analyze()
        pdf_bytes = await run_in_threadpool(
            generate_quality_pdf_report,
            df,
            analysis_snapshot,
            dataset_label,
            applied_count,
        )
        return StreamingResponse(
            BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )

    if fmt == "json":
        def _build_json_bytes() -> bytes:
            json_text = df.to_json(orient="records", date_format="iso")
            return json_text.encode("utf-8")

        json_bytes = await run_in_threadpool(_build_json_bytes)
        return Response(
            content=json_bytes,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )

    if fmt in {"xlsx", "xls"}:
        def _build_xlsx() -> bytes:
            xlsx_buf = BytesIO()
            with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Cleaned Data")
            xlsx_buf.seek(0)
            return xlsx_buf.getvalue()

        xlsx_bytes = await run_in_threadpool(_build_xlsx)
        return StreamingResponse(
            BytesIO(xlsx_bytes),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
        )

    output = BytesIO()
    df.to_csv(output, index=False)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )

# -----------------------------
# QA Report
# -----------------------------
@app.get("/qa-report")
async def qa_report():
    if GLOBAL_DF is None:
        return JSONResponse(
            status_code=400,
            content={"error": "No data uploaded"},
        )

    schema_mapping = GLOBAL_DF.attrs.get("schema_mapping") or {}
    effective_mapping = _resolve_effective_mapping(schema_mapping)
    agent = DataQualityAgent(GLOBAL_DF, confirmed_schema_mapping=effective_mapping)
    result = await run_in_threadpool(agent.analyze)
    return json_safe(result)

# -----------------------------
# Run Server
# -----------------------------
if __name__ == "__main__":
    uvicorn.run(
        "backend_server:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
