
"""
LLM Configuration for Data Guardian AI.
Supports Google Gemini 3.8 Flash with automatic fallback to Ollama / rules.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

# Gemini Configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()

# Local Ollama Configuration (Fallback)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
MODEL_NAME = os.getenv("MODEL_NAME", "llama3.1:8b")

# Timeout per request (seconds)
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "45"))

# Deterministic output
TEMPERATURE = 0.1

# Hard limits
MAX_TOKENS = 512

# Retry behavior
MAX_RETRIES = 2
RETRY_BACKOFF = 1.5

# Selective-LLM safety thresholds
LLM_CACHE_SIZE = 256
MAX_LLM_ROWS_PER_ANALYSIS = 200
LARGE_DATASET_THRESHOLD = 500
LLM_REQUEST_BUDGET_PER_ANALYSIS = 25
