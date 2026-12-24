"""Structured human-readable PDF report generator for cleaned datasets."""

from datetime import datetime, timezone
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional

import pandas as pd
from fpdf import FPDF


def sanitize_dataset_base_name(dataset_name: Optional[str]) -> str:
    """Return a clean filesystem-safe base name without extension."""
    if not dataset_name:
        return "dataset"
    base = os.path.splitext(str(dataset_name).strip())[0]
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", base).strip("._-")
    return cleaned or "dataset"


def build_export_filename(dataset_name: Optional[str], fmt: str) -> str:
    """Build export filename '<dataset_name>_cleaned_data.<ext>' or '<dataset_name>_cleaned_report.pdf'."""
    base = sanitize_dataset_base_name(dataset_name)
    normalized_fmt = str(fmt or "csv").lower().strip()
    if normalized_fmt == "pdf":
        return f"{base}_cleaned_report.pdf"
    if normalized_fmt == "json":
        return f"{base}_cleaned_data.json"
    if normalized_fmt in {"xlsx", "xls"}:
        return f"{base}_cleaned_data.xlsx"
    return f"{base}_cleaned_data.csv"


def _pdf_text(value: Any, max_len: int = 90) -> str:
    """Convert any value to single-line Latin-1-safe text for core PDF fonts."""
    if value is None:
        return "-"
    try:
        if pd.isna(value):
            return "-"
    except Exception:
        pass
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text:
        return "-"
    text = unicodedata.normalize("NFKD", text).encode("latin-1", "replace").decode("latin-1")
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


class _ReportPDF(FPDF):
    def __init__(self, dataset_label: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.dataset_label = _pdf_text(dataset_label, 60)
        self.set_auto_page_break(auto=True, margin=15)

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 6, f"Data Guardian AI Report  |  Dataset: {self.dataset_label}", new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 130, 145)
        self.cell(0, 8, f"Page {self.page_no()}", align="R")

    def section_title(self, title: str) -> None:
        self.ln(3)
        self.set_font("Helvetica", "B", 11)
        self.set_text_color(30, 41, 59)
        self.set_fill_color(238, 242, 255)
        self.cell(0, 7, f"  {_pdf_text(title, 80)}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def table_row(
        self,
        values: List[Any],
        widths: List[float],
        header: bool = False,
        fill: bool = False,
    ) -> None:
        self.set_font("Helvetica", "B" if header else "", 8)
        if header:
            self.set_fill_color(51, 65, 85)
            self.set_text_color(255, 255, 255)
            do_fill = True
        else:
            self.set_fill_color(248, 250, 252)
            self.set_text_color(30, 41, 59)
            do_fill = fill

        for val, width in zip(values, widths):
            max_chars = max(8, int(width * 0.55))
            self.cell(width, 6, _pdf_text(val, max_chars), border=1, fill=do_fill)
        self.ln()


def generate_quality_pdf_report(
    cleaned_df: pd.DataFrame,
    analysis_data: Optional[Dict[str, Any]],
    dataset_name: Optional[str] = None,
    applied_fixes_count: int = 0,
) -> bytes:
    """Build a structured, human-readable PDF report describing quality metrics and cleaned rows."""
    safe_label = dataset_name or "Uploaded Dataset"
    analysis = analysis_data or {}
    metrics = analysis.get("metrics") or {}
    profile = analysis.get("profile") or {}
    schema_mapping = analysis.get("schema_mapping") or profile.get("mapping") or {}

    total_rows = int(analysis.get("rows") or metrics.get("total_rows") or len(cleaned_df))
    total_cols = int(profile.get("column_count") or len(cleaned_df.columns))
    score = float(analysis.get("quality_score") or analysis.get("score") or 0.0)
    rating = "Production Ready" if score >= 80 else ("Needs Attention" if score >= 50 else "Critical Issues")

    pdf = _ReportPDF(safe_label)
    pdf.add_page()

    # Title Banner
    pdf.set_fill_color(67, 56, 202)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 11, "  Data Guardian AI - Cleaned Data & Quality Report", fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.set_fill_color(241, 245, 249)
    pdf.set_text_color(30, 41, 59)
    pdf.set_font("Helvetica", "", 9)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    meta_line = (
        f"Dataset: {_pdf_text(safe_label, 45)}   |   "
        f"Rows: {total_rows:,}   |   Columns: {total_cols}   |   "
        f"Generated: {generated_at}"
    )
    pdf.cell(0, 7, f"  {meta_line}", fill=True, new_x="LMARGIN", new_y="NEXT")
    if applied_fixes_count > 0:
        pdf.cell(
            0,
            6,
            f"  User-accepted auto-fixes applied before export: {applied_fixes_count}",
            fill=True,
            new_x="LMARGIN",
            new_y="NEXT",
        )

    # Section 1: Quality Score Summary
    pdf.section_title("1. Executive Quality Summary")
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 8, f"Overall Quality Score: {score:.1f} / 100  ({rating})", new_x="LMARGIN", new_y="NEXT")

    clean_summary = analysis.get("cleaning_summary") or {}
    if isinstance(clean_summary, dict) and clean_summary:
        s_before = float(clean_summary.get("score_before", score))
        s_after = float(clean_summary.get("score_after", score))
        delta = float(clean_summary.get("score_delta", s_after - s_before))
        sign = "+" if delta >= 0 else ""
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(21, 128, 61)
        pdf.cell(
            0,
            6,
            (
                f"Auto-Clean Applied: Score {s_before:.1f} -> {s_after:.1f} ({sign}{delta:.1f})  |  "
                f"Cells Repaired: {int(clean_summary.get('cells_cleaned', 0)):,}  |  "
                f"Duplicates Removed: {int(clean_summary.get('duplicates_removed', 0)):,}"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )

    comp = float(analysis.get("completeness_score") or 0.0) * 100
    val = float(analysis.get("validity_score") or 0.0) * 100
    uniq = float(analysis.get("uniqueness_score") or 0.0) * 100
    cons = float(analysis.get("consistency_score") or 0.0) * 100

    pdf.table_row(["Dimension", "Weight", "Score", "Key Counters"], [48, 22, 26, 94], header=True)
    pdf.table_row(
        ["Completeness", "35%", f"{comp:.1f}%", f"Missing cells: {metrics.get('missing_fields', 0):,}"],
        [48, 22, 26, 94],
        fill=False,
    )
    pdf.table_row(
        ["Validity", "35%", f"{val:.1f}%", f"Invalid cells: {metrics.get('invalid_fields', 0):,}"],
        [48, 22, 26, 94],
        fill=True,
    )
    pdf.table_row(
        [
            "Uniqueness",
            "20%",
            f"{uniq:.1f}%",
            f"Duplicate rows: {metrics.get('duplicate_rows', 0):,} (pairs: {metrics.get('duplicate_pairs', 0):,})",
        ],
        [48, 22, 26, 94],
        fill=False,
    )
    pdf.table_row(
        ["Consistency", "10%", f"{cons:.1f}%", f"Violations: {metrics.get('consistency_violations', 0):,}"],
        [48, 22, 26, 94],
        fill=True,
    )
    pdf.ln(2)
    pdf.table_row(
        ["Clean Rows", "Affected Rows", "Total Issues", "Auto-Fix Suggestions"],
        [47.5, 47.5, 47.5, 47.5],
        header=True,
    )
    pdf.table_row(
        [
            f"{metrics.get('clean_rows', 0):,}",
            f"{metrics.get('affected_rows', 0):,}",
            f"{analysis.get('total_issues_count', metrics.get('total_issue_count', 0)):,}",
            f"{analysis.get('total_suggestions_count', metrics.get('suggestions_count', 0)):,}",
        ],
        [47.5, 47.5, 47.5, 47.5],
    )

    # Section 2: Detected Schema Mapping
    mapped_entries = [
        (field, entry)
        for field, entry in schema_mapping.items()
        if isinstance(entry, dict) and entry.get("source_column")
    ]
    if mapped_entries:
        pdf.section_title("2. Detected Business Schema Mapping")
        pdf.table_row(["Canonical Field", "Source Column", "Status", "Confidence"], [42, 74, 42, 32], header=True)
        for idx, (field, entry) in enumerate(mapped_entries):
            conf = f"{round(float(entry.get('confidence', 0.0)) * 100)}%"
            pdf.table_row(
                [field, entry.get("source_column"), entry.get("status", "suggested"), conf],
                [42, 74, 42, 32],
                fill=(idx % 2 == 1),
            )

    # Section 3: Column Profile
    columns = profile.get("columns") or []
    if columns:
        pdf.section_title("3. Column Profile Summary")
        pdf.table_row(["Column Name", "Type", "Missing %", "Distinct", "Cardinality"], [68, 28, 28, 30, 36], header=True)
        for idx, col in enumerate(columns[:35]):
            pdf.table_row(
                [
                    col.get("source_column"),
                    col.get("inferred_type"),
                    f"{float(col.get('null_percentage', 0.0)):.1f}%",
                    f"{col.get('distinct_count', 0):,}",
                    col.get("cardinality", "-"),
                ],
                [68, 28, 28, 30, 36],
                fill=(idx % 2 == 1),
            )

    # Section 4: Top Validation Issues
    issues = analysis.get("issues") or []
    pdf.section_title("4. Sample Validation Issues")
    if not issues:
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(22, 163, 74)
        pdf.cell(0, 6, "No validation issues detected.", new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.table_row(["Row", "Field", "Status", "Severity", "Description"], [18, 38, 24, 22, 88], header=True)
        for idx, issue in enumerate(issues[:25]):
            row_num = f"#{int(issue.get('row', 0)) + 1}"
            pdf.table_row(
                [
                    row_num,
                    issue.get("field"),
                    issue.get("status"),
                    issue.get("severity"),
                    issue.get("message") or issue.get("issue"),
                ],
                [18, 38, 24, 22, 88],
                fill=(idx % 2 == 1),
            )

    # Section 5: Sample Duplicate Pairs
    duplicates = analysis.get("duplicates") or []
    if duplicates:
        pdf.section_title("5. Sample Duplicate Record Pairs")
        pdf.table_row(["Row 1", "Row 2", "Record 1", "Record 2", "Confidence"], [18, 18, 62, 62, 30], header=True)
        for idx, dup in enumerate(duplicates[:15]):
            pdf.table_row(
                [
                    f"#{int(dup.get('row_1', 0)) + 1}",
                    f"#{int(dup.get('row_2', 0)) + 1}",
                    dup.get("company_1"),
                    dup.get("company_2"),
                    f"{round(float(dup.get('confidence', 0.0)) * 100)}%",
                ],
                [18, 18, 62, 62, 30],
                fill=(idx % 2 == 1),
            )

    # Section 6: Cleaned Dataset Preview
    if cleaned_df is not None and not cleaned_df.empty:
        preview_cols = list(cleaned_df.columns)[:6]
        pdf.section_title(f"6. Cleaned Data Preview (First {min(15, len(cleaned_df))} Rows, {len(preview_cols)} of {len(cleaned_df.columns)} Cols)")
        col_w = round(190.0 / max(1, len(preview_cols)), 2)
        widths = [col_w] * len(preview_cols)
        pdf.table_row([str(c) for c in preview_cols], widths, header=True)
        for idx, (_, row) in enumerate(cleaned_df[preview_cols].head(15).iterrows()):
            pdf.table_row([row[c] for c in preview_cols], widths, fill=(idx % 2 == 1))

    return bytes(pdf.output())
