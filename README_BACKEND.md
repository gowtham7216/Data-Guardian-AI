# Data Guardian AI - Backend Server

## Quick Start

### Option 1: Using the Standalone Script (Recommended)

**Windows:**
```bash
start_backend.bat
```

**Linux/Mac:**
```bash
chmod +x start_backend.sh
./start_backend.sh
```

### Option 2: Direct Python Command

```bash
python backend_server.py
```

### Option 3: Using Uvicorn (Traditional Method)

```bash
python -m uvicorn backend_server:app --reload --host 0.0.0.0 --port 8000
```

## Server Information

- **URL:** http://localhost:8000
- **API Documentation:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health

## API Endpoints

### POST /analyze
Upload and analyze a CSV or Excel file for data quality issues.

**Request:** Multipart form data with file
**Response:** Analysis results with issues, duplicates, and suggestions

### POST /chat
Ask questions about your uploaded dataset.

**Request:** JSON with `question` field
**Response:** JSON with `answer` field

### POST /export
Export cleaned data in CSV or JSON format.

**Request:** JSON with `format` (csv/json) and optional `accepted_suggestions`
**Response:** File download

### GET /qa-report
Get comprehensive QA report for uploaded data.

**Response:** Detailed report with metrics and issues

## CORS Configuration

The backend is configured to allow requests from:
- http://localhost:5173 (Vite default)
- http://127.0.0.1:5173
- http://localhost:3000
- http://127.0.0.1:3000

## Troubleshooting

### Port Already in Use
If port 8000 is already in use:
1. Find the process: `netstat -ano | findstr :8000` (Windows) or `lsof -i :8000` (Linux/Mac)
2. Kill the process or change the port in `backend_server.py`

### Dependencies Missing
Install all dependencies:
```bash
pip install -r requirements.txt
```

### CORS Errors
Make sure the frontend URL matches one of the allowed origins in the CORS configuration.

## File Structure

```
Hackathon/
├── backend_server.py      # Standalone backend server
├── start_backend.bat       # Windows startup script
├── start_backend.sh        # Linux/Mac startup script
├── requirements.txt        # Python dependencies
├── app/                    # Backend modules
│   ├── main.py           # Original FastAPI app (alternative)
│   ├── validator.py      # Data validation
│   ├── deduplicator.py   # Duplicate detection
│   ├── ai_cleaner.py     # AI-powered cleaning
│   └── data_quality_agent.py  # Main quality agent
└── README_BACKEND.md     # This file
```

## Notes

- The backend uses in-memory storage (GLOBAL_DF) for the current session
- File uploads are processed immediately and stored in memory
- The server auto-reloads on code changes when using `--reload` flag
- All endpoints return JSON except `/export` which returns files

## Frontend Client

- Single unified React/Vite frontend: `http://localhost:5173`
- Modern Tailwind CSS styling with Gemini 3.8 Flash real-time status
- 1-click sample loaders for instant demo testing

