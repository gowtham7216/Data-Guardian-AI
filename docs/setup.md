# Setup Guide — Data Guardian AI

## 1. System Prerequisites

- **OS:** Windows 11 (or Windows 10 / Linux / macOS)
- **Python:** 3.12 or newer (verified locally on Python 3.13)
- **Node.js & npm:** Node.js 18+ and npm
- **Optional Local LLM:** [Ollama](https://ollama.com/) with `llama3.1:8b` (`ollama pull llama3.1:8b`)

---

## 2. Environment Configuration

Create a local `.env` file from the provided template:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:
- Set `GEMINI_API_KEY` if you want Google Gemini (`gemini-3.8-flash`) enabled as the primary LLM.
- Leave `GEMINI_API_KEY` empty (or omit it) to run purely offline using deterministic rules + local Ollama (`OLLAMA_BASE_URL=http://localhost:11434`, `MODEL_NAME=llama3.1:8b`).

> **Security:** `.env` is listed in `.gitignore`. Never commit real API keys to GitHub.

---

## 3. Backend Installation

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### Troubleshooting on Windows
- **PowerShell script execution disabled:** Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or activate using Command Prompt (`.\.venv\Scripts\activate.bat`).
- **Windows Smart App Control / Application Control blocks `.venv\Scripts\pip.exe`:** Deactivate `.venv` (`deactivate`) and install packages with your signed Python binary:
  ```powershell
  python -m pip install -r requirements.txt
  ```

---

## 4. Frontend Installation

From the repository root:

```powershell
cd frontend
npm install
cd ..
```

---

## 5. Running the Application

Start both servers in separate terminals:

**Terminal 1 — Backend (FastAPI on port 8000):**
```powershell
python backend_server.py
```

**Terminal 2 — Frontend (Vite dev server on port 5173):**
```powershell
cd frontend
npm run dev
```

Verify:
- Health endpoint: `http://localhost:8000/health`
- Swagger API docs: `http://localhost:8000/docs`
- Web UI: `http://localhost:5173`

*(Note: `app/main.py` also provides an alternate FastAPI entrypoint that serves the prebuilt `static/` bundle at `/ui`, while active development uses `backend_server.py` + `frontend/`.)*

---

## 6. Running Tests & Linters

```powershell
# Backend tests (requires pytest and httpx for FastAPI TestClient)
python -m pip install pytest httpx
python -m pytest -q

# Frontend lint & build verification
cd frontend
npm run lint
npm run build
```
