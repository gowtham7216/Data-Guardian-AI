# Data Guardian AI

**A Hybrid Framework for Business Data Quality Profiling, Validation, and Automated Cleaning**

Data Guardian AI is a full-stack data engineering and data quality platform built with **FastAPI**, **Pandas/NumPy**, **RapidFuzz**, **React + Vite**, and **selective LLM assistance** (Google Gemini with local Ollama fallback). It analyzes messy business and B2B datasets, detects schema and record-level quality issues, identifies duplicate candidates using blocked fuzzy matching, applies deterministic and reversible automated cleaning, and exports cleaned datasets alongside audit change logs and PDF quality reports.

---

## Problem Statement

Business datasets (CRM exports, sales leads, supplier/vendor directories, and universal tabular records) frequently contain inconsistent formatting, invalid emails/URLs/phone numbers, mixed country representations, chronological errors, missing values, and near-duplicate entities (such as `Acme Corp.` vs. `Acme Corporation Inc`). Manual spreadsheet cleanup does not scale, while purely LLM-based cleaning can hallucinate or alter business facts unpredictably and incur high latency/cost on large datasets.

## Project Objectives

1. **Automated Schema & Data Profiling:** Infer column types, missingness, uniqueness, and canonical business field mappings with confidence scores and human confirmation.
2. **Reliable Rule-Based Validation:** Evaluate completeness, validity, uniqueness, and consistency across business and general tabular columns while separating errors, warnings, and missing values.
3. **Scalable Duplicate Candidate Detection:** Use candidate blocking and RapidFuzz string similarity to flag exact duplicates and uncertain fuzzy duplicate candidates for human review without auto-merging uncertain matches.
4. **Deterministic & Reversible AutoClean:** Apply safe, rule-based formatting and canonicalization fixes to a working copy while preserving the original dataset and logging every before/after change.
5. **Selective Hybrid LLM Assistance:** Route only ambiguous/uncertain records or natural-language Q&A queries to Google Gemini or a local Ollama model under strict token, row, and request-budget caps.
6. **Transparent Quality Scoring & Export:** Compute an explainable 4-dimension quality score and export cleaned CSV, JSON, XLSX, and PDF summary reports.

---

## Key Features

- **Multi-Format Upload & Built-In Samples:** Upload `.csv`, `.json` (array, `{records/data/rows/items}`, or NDJSON), `.xlsx`, or `.xls` files (up to 500 MB), or test immediately with bundled messy CRM, Sales Leads, and Supplier Vendor samples.
- **Schema Mapping & Confirmation:** Suggests canonical mappings (`company`, `title`, `email`, `phone`, `domain`, `website`, `country`, `industry`, `job_function`), flags low-confidence or incompatible columns (`review_required`), and lets users confirm, modify, or reject mappings with live revalidation.
- **Rule-Based Validation & Custom Rules:** Built-in checks for emails, international phones, URLs/domains, countries, dates/chronology, non-negative/numeric ranges, and user-defined custom validation rules (`not_null`, regex, allowed values, numeric bounds).
- **Blocked Fuzzy Duplicate Detection:** Normalizes company names, strips legal suffixes (`Inc`, `Ltd`, `LLC`, `GmbH`, `Pvt`, etc.), blocks candidates to avoid quadratic all-pairs scans, scores multi-attribute similarity, and separates **confirmed/exact duplicates** (`>= 0.82`) from **review candidates** (`>= 0.62` and `< 0.82`).
- **4-Dimension Quality Scoring:** Weighted score combining Completeness (35%), Validity (35%), Uniqueness (20%), and Consistency (10%), tracking unique affected rows vs. clean rows.
- **Deterministic AutoClean + Audit Change Log:** Normalizes text, whitespace, casing, countries, dates, URLs, emails, and optional deduplication/chronology/outlier/imputation presets—always keeping the raw uploaded dataset available for one-click reset (`/clean/reset`) and paginated change-log inspection (`/clean/changelog`).
- **Selective LLM Integration & Data ChatBot:** Uses Google Gemini (`google-genai`) when `GEMINI_API_KEY` is configured and automatically falls back to local Ollama (`llama3.1:8b`) for uncertain rows and interactive dataset Q&A (`/chat`).
- **Multi-Format Export:** Download cleaned datasets in CSV, JSON, or Excel (`.xlsx`), plus a structured PDF Quality Report (`fpdf2`).

---

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite Frontend\n(Overview, Schema, Issues, Explorer, ChatBot)"]
    API["FastAPI Backend\n(backend_server.py)"]
    Prof["Profiler & Schema Mapper\n(data_profiler, schema_mapping,\nschema_canonicalizer)"]
    Val["Rule Engine\n(validator.py)"]
    Dedup["Fuzzy Deduplicator\n(deduplicator.py + RapidFuzz)"]
    Agent["Orchestrator & Scorer\n(data_quality_agent.py)"]
    Clean["Deterministic AutoClean\n(cleaner.py)"]
    LLM["Selective LLM Layer\n(ai_cleaner.py: Gemini -> Ollama)"]
    Exp["Exporters\n(CSV, JSON, XLSX, pdf_report.py)"]

    UI <-->|"HTTP / JSON (CORS)"| API
    API --> Prof --> Agent
    Agent --> Val
    Agent --> Dedup
    Agent --> LLM
    API --> Clean
    API --> Exp
```

See [docs/architecture.md](docs/architecture.md) for detailed module responsibilities, scoring weights, and duplicate thresholds.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 19, Vite 7, Tailwind CSS 4, Framer Motion, Recharts, Axios, Lucide React |
| **Backend API** | Python 3.12+, FastAPI, Uvicorn, Pydantic |
| **Data & Matching** | Pandas, NumPy, RapidFuzz (`fuzz` & `Levenshtein`), OpenPyXL, Tabulate |
| **AI / LLM** | Google GenAI SDK (`google-genai`), Ollama REST API (`llama3.1:8b` fallback) |
| **Reporting & Config** | FPDF2 (PDF reports), `python-dotenv` |
| **Testing** | Pytest, FastAPI `TestClient` (`httpx`), ESLint |

---

## Project Folder Structure

```text
.
├── app/
│   ├── ai_cleaner.py           # Gemini primary + Ollama fallback LLM client & JSON parser
│   ├── business_extractor.py   # Unstructured business text detection & field extraction
│   ├── cleaner.py              # Vectorized deterministic AutoClean & change-log engine
│   ├── config.py               # Optional reference lookup loader (job_function mapping)
│   ├── data_profiler.py        # Type inference, profiling stats, & schema alias matching
│   ├── data_quality_agent.py   # End-to-end quality scoring, issue accounting & selective LLM
│   ├── deduplicator.py         # Candidate blocking & RapidFuzz similarity deduplication
│   ├── llm_config.py           # Environment-backed LLM settings & safety budgets
│   ├── main.py                 # Alternate static-UI FastAPI entrypoint (/ui mount)
│   ├── pdf_report.py           # Structured A4 PDF quality report generator (fpdf2)
│   ├── schema_canonicalizer.py # Safe promotion & application of confirmed schema mappings
│   ├── schema_mapping.py       # Suggested/confirmed/rejected schema status validation
│   └── validator.py            # Rule-based business, universal, chronology & custom validation
├── data/                       # Small demo CSVs
├── docs/                       # Detailed architecture, setup, and usage documentation
├── exports/                    # Sample PDF report artifact (generated data files gitignored)
├── frontend/
│   ├── src/
│   │   ├── components/         # Dashboard, FileUpload, SchemaMapping, Profile, IssuesList,
│   │   │                       # AutoCleanPanel, DataTable, ChatBot, MotionPrimitives, ToastViewport
│   │   ├── context/            # DataContext, ThemeContext, ToastContext
│   │   ├── App.jsx             # Main tabbed workspace & export toolbar
│   │   └── main.jsx            # React entrypoint
│   ├── package.json
│   └── vite.config.js
├── static/                     # Prebuilt static UI bundle (used by app/main.py)
├── tests/                      # Pytest unit & integration tests (10 test modules)
├── backend_server.py           # Primary FastAPI backend server (port 8000)
├── business_crm_messy.csv      # Built-in CRM sample dataset
├── sales_leads_messy.csv       # Built-in sales leads sample dataset
├── supplier_vendor_messy.csv   # Built-in supplier/vendor sample dataset
├── requirements.txt            # Python runtime dependencies
├── start_backend.bat           # Windows backend launcher script
├── .env.example                # Safe environment variable template
└── .gitignore
```

---

## Installation & Setup

### Prerequisites
- **Python 3.12+**
- **Node.js 18+** and **npm**
- *(Optional)* **Google Gemini API Key** or local **Ollama** (`ollama serve` + `ollama pull llama3.1:8b`) for LLM features

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your credentials (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

### 2. Backend Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

> **Windows Note:** If Windows Smart App Control / Application Control blocks `.venv\Scripts\pip.exe`, deactivate the venv (`deactivate`) or use `python -m pip install -r requirements.txt` with your signed Python installation.

### 3. Frontend Setup

```powershell
cd frontend
npm install
cd ..
```

For full troubleshooting and Ollama setup instructions, see [docs/setup.md](docs/setup.md).

---

## Running the Application

Start the backend and frontend in two separate terminals from the repository root:

**Terminal 1 — FastAPI Backend (`http://localhost:8000`):**
```powershell
python backend_server.py
```
*(Or double-click `start_backend.bat` on Windows.)*

**Terminal 2 — React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd frontend
npm run dev
```

Open **`http://localhost:5173`** in your browser. Interactive Swagger API documentation is available at **`http://localhost:8000/docs`**.

---

## API Overview

Primary endpoints exposed by `backend_server.py`:

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Returns server status and active LLM provider (`Google Gemini` or `Ollama (Local)`). |
| `POST` | `/analyze` | Uploads a CSV, JSON, or Excel file and runs profiling, mapping, validation, dedup, and scoring. |
| `GET` | `/load-sample/{sample_name}` | Loads a bundled sample (`crm`, `sales`, `vendor`). |
| `GET` / `POST` | `/schema`, `/schema/confirm`, `/schema/revalidate` | Inspects, confirms/rejects schema mappings, and triggers revalidation. |
| `GET` / `POST` | `/validation/rules` | Reads or applies custom column validation rules and revalidates. |
| `POST` | `/clean` | Runs deterministic AutoClean options on a copy of the active dataset and returns updated metrics. |
| `GET` | `/clean/changelog` | Returns paginated before/after cleaning audit entries. |
| `POST` | `/clean/reset` | Restores the active dataset back to the original uploaded raw data. |
| `POST` | `/chat` | Answers dataset questions using deterministic handlers or LLM fallback. |
| `POST` | `/export` | Exports cleaned data as `csv`, `json`, `xlsx`, or `pdf` report. |
| `GET` | `/qa-report` | Generates a full JSON quality assurance report for the active dataset. |

---

## Screenshots

> Add UI screenshots under `docs/screenshots/` before publishing final documentation if desired.

| View | Preview Placeholder |
|---|---|
| **Upload & Quick Samples** | `![Upload Modal](docs/screenshots/upload.png)` |
| **Quality Dashboard & AutoClean** | `![Quality Dashboard](docs/screenshots/dashboard.png)` |
| **Schema Mapping & Profile** | `![Schema Mapping](docs/screenshots/schema-profile.png)` |
| **Issues, Duplicates & AI Suggestions** | `![Issues & Auto-Fix](docs/screenshots/issues-duplicates.png)` |
| **Data Explorer & ChatBot** | `![Data Explorer](docs/screenshots/data-explorer.png)` |

---

## Testing Instructions

### Backend Tests (`pytest`)
Install test tools if not already installed, then run the suite from the project root:

```powershell
python -m pip install pytest httpx
python -m pytest -q
```

### Frontend Checks (`eslint` & production build)

```powershell
cd frontend
npm run lint
npm run build
```

---

## Future Enhancements

- Persist uploaded datasets, cleaning sessions, and audit logs in PostgreSQL or SQLite instead of in-memory server state.
- Externalize `API_BASE_URL` in the React components via `import.meta.env.VITE_API_BASE_URL` for multi-environment deployment.
- Add role-based authentication and background job queues (e.g., Celery/ARQ) for multi-user large-file processing.
- Expand international phone/postal validation with country-specific rulesets (`phonenumbers` / ISO-3166 lookup).

---

## Author & Contributing

**Final Year Engineering Project — Data Guardian AI**

Contributions, issues, and feature requests are welcome:
1. Fork the repository.
2. Create a feature branch (`git checkout -b feature/your-feature`).
3. Commit your changes with clear messages.
4. Push to your fork and open a Pull Request.
