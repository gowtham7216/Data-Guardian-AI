# System Architecture — Data Guardian AI

## 1. End-to-End Execution Flow

1. **Ingestion (`backend_server.py`):**
   - `/analyze` accepts `.csv`, `.json` (array, `{records|data|rows|items}`, or NDJSON), and `.xlsx`/`.xls` files up to `500 MB`, or `/load-sample/{sample_name}` loads bundled sample CSVs (`business_crm_messy.csv`, `sales_leads_messy.csv`, `supplier_vendor_messy.csv`).
   - Column names are normalized (`lowercase`, stripped) and a deep raw copy (`GLOBAL_RAW_DF`) is retained separately from the working copy (`GLOBAL_DF`).
2. **Profiling & Schema Mapping (`app/data_profiler.py`, `app/schema_mapping.py`, `app/schema_canonicalizer.py`):**
   - Infers column types, null/missing rates, distinct counts, and dataset domain.
   - Maps columns to expected canonical business fields (`company`, `title`, `email`, `phone`, `domain`, `website`, `country`, `industry`, `job_function`) with confidence scores and status (`suggested`, `review_required`, `confirmed`, `rejected`, `unmapped`).
   - High-confidence (`>= 0.85`) mappings can be auto-promoted for validation unless manual confirmation/rejection overrides them; `/schema/confirm` and `/schema/revalidate` preserve explicit user choices.
3. **Rule-Based Validation (`app/validator.py`):**
   - Validates structured business columns, universal tabular columns, chronological date pairs, email/domain consistency, and user-defined custom rules (`/validation/rules`).
   - Separates missing tokens from malformed/invalid values and distinguishes severity (`HIGH`, `MEDIUM`, `LOW`, `INFO`) so informational hints do not falsely classify valid rows as broken.
   - Tracks unique affected rows (`Clean Rows + Affected Rows = Total Rows`).
4. **Fuzzy Duplicate Detection (`app/deduplicator.py`):**
   - Normalizes company names, strips punctuation/whitespace, and removes common legal suffixes (`Inc`, `Ltd`, `LLC`, `GmbH`, `Pvt`, `Pte`, etc.).
   - Uses candidate blocking to avoid full $O(N^2)$ comparisons on large datasets.
   - Compares weighted attributes (`company` 0.35, `email` 0.25, `phone` 0.15, `domain` 0.10, `website` 0.10, `country` 0.05) using RapidFuzz similarity.
   - Distinguishes **exact/high-confidence duplicates** (`DUPLICATE_THRESHOLD = 0.82`) from **potential duplicate candidates requiring human review** (`REVIEW_THRESHOLD = 0.62` to `< 0.82`). Uncertain fuzzy matches are never auto-merged.
5. **Quality Scoring & Selective LLM (`app/data_quality_agent.py`, `app/ai_cleaner.py`, `app/llm_config.py`):**
   - Computes overall quality score using fixed weights:
     $$\text{Score} = 0.35 \cdot \text{Completeness} + 0.35 \cdot \text{Validity} + 0.20 \cdot \text{Uniqueness} + 0.10 \cdot \text{Consistency}$$
   - Applies deterministic fixes before consulting LLMs. Only ambiguous/uncertain rows (within configured safety caps: `MAX_LLM_ROWS_PER_ANALYSIS = 200`, `LLM_REQUEST_BUDGET_PER_ANALYSIS = 25`, `LLM_CACHE_SIZE = 256`) are routed to Google Gemini or local Ollama fallback.
6. **Automated Cleaning & Audit Trail (`app/cleaner.py`):**
   - `/clean` operates on a copy of `GLOBAL_DF` using deterministic steps (whitespace/text normalization, country alias standardization, URL/email typo fixes, type/date standardization, optional exact deduplication, chronology repair, outlier clipping, or missing imputation).
   - Every cell change is recorded in `GLOBAL_CLEAN_CHANGE_LOG` (`row`, `column`, `before`, `after`, `reason`, `category`) and exposed via `/clean/changelog`.
   - `/clean/reset` restores `GLOBAL_DF` from `GLOBAL_RAW_DF` without re-uploading.
7. **Export & Reporting (`backend_server.py`, `app/pdf_report.py`):**
   - `/export` applies any user-accepted suggestion payloads on a working copy and outputs `csv`, `json`, `xlsx`, or an A4 PDF summary report (`fpdf2`).

---

## 2. Frontend Architecture (`frontend/src/`)

- **State & Contexts (`context/`):** `DataContext` holds active `analysisData`, accepted AI suggestions, and upload state; `ThemeContext` manages light/dark theme; `ToastContext` manages live notifications.
- **Workspace Views (`App.jsx` & `components/`):**
  - `FileUpload`: Drag-and-drop upload modal with progress stages and 1-click sample loaders.
  - `Dashboard` & `AutoCleanPanel`: Quality score ring, 4-dimension Recharts breakdown, row health summary, and configurable AutoClean presets/toggles + reset.
  - `Profile` & `SchemaMapping`: Interactive column-to-canonical-field review (`confirm`/`reject`/`reassign`) and column statistics.
  - `IssuesList`: Paginated tabs for Validation Issues (including custom rule builder), Duplicate Candidates, and AI Suggestions with batch accept/clear controls.
  - `DataTable`: Searchable, sortable preview of dataset records.
  - `ChatBot`: Floating Q&A assistant backed by `/chat`.
