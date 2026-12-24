"""
Safe LLM Caller for Data Guardian AI.
- Prioritizes Google Gemini 3.8 Flash for ultra-fast, high-precision responses.
- Falls back to local Ollama if offline or if no Gemini key is provided.
- Safe JSON extraction & error resilience.
"""

import json
import logging
import time
from typing import Any, Dict, Optional

import requests

from app.llm_config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    MAX_RETRIES,
    MAX_TOKENS,
    MODEL_NAME,
    OLLAMA_BASE_URL,
    REQUEST_TIMEOUT,
    RETRY_BACKOFF,
    TEMPERATURE,
)

logger = logging.getLogger("ai_cleaner")

_gemini_client = None

def _get_gemini_client():
    global _gemini_client
    if _gemini_client is not None:
        return _gemini_client
    if GEMINI_API_KEY:
        try:
            from google import genai
            from google.genai import types
            _gemini_client = genai.Client(
                api_key=GEMINI_API_KEY,
                http_options=types.HttpOptions(timeout=min(10, REQUEST_TIMEOUT) * 1000),
            )
            return _gemini_client
        except Exception as e:
            logger.warning(f"Failed to initialize Gemini client: {e}")
            return None
    return None


def call_gemini(prompt: str) -> Optional[str]:
    """Call Google Gemini Flash with configured timeouts."""
    client = _get_gemini_client()
    if not client:
        return None

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
        )
        if response and response.text:
            return response.text.strip()
    except Exception as exc:
        logger.warning(f"Gemini generation error: {exc}")
        return None

    return None


def _call_ollama(prompt: str) -> str:
    """Call local Ollama fallback safely."""
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "temperature": TEMPERATURE,
        "num_predict": MAX_TOKENS,
        "stream": False,
    }

    url = f"{OLLAMA_BASE_URL}/api/generate"
    last_error: Optional[str] = None

    for attempt in range(MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}"
                raise RuntimeError(last_error)

            data = resp.json()
            output = str(data.get("response", "")).strip()
            if not output:
                last_error = "Empty response"
                raise ValueError(last_error)

            return output

        except requests.exceptions.Timeout as exc:
            last_error = f"timeout: {exc}"
        except requests.exceptions.ConnectionError as exc:
            last_error = f"ollama unavailable: {exc}"
        except requests.exceptions.RequestException as exc:
            last_error = f"request error: {exc}"
        except (TypeError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            last_error = str(exc)

        if attempt < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF * (attempt + 1))
        else:
            break

    return f"Error: LLM call failed ({last_error})"


def call_llama(prompt: str) -> str:
    """
    Main LLM entrypoint:
    1. Attempts Gemini 3.8 Flash first (instant & high accuracy).
    2. Gracefully falls back to local Ollama if Gemini is unavailable.
    """
    if GEMINI_API_KEY:
        gemini_res = call_gemini(prompt)
        if gemini_res:
            return gemini_res

    # Fallback to local Ollama
    return _call_ollama(prompt)


# Alias for modern code
call_llm = call_llama


def _safe_json_from_response(raw_text: str) -> Any:
    """Extract and parse JSON object from raw LLM output safely."""
    if not raw_text:
        return None

    text = raw_text.strip()
    # Strip markdown code blocks if wrapped
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    if text.startswith("{") and text.endswith("}"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None

    return None


def ai_suggestions(dataset_summary: str) -> Dict[str, Any]:
    """Generate smart AI suggestions based on dataset summary."""
    prompt = f"""
Analyze this dataset summary and suggest 3 high-impact data cleaning or quality steps:
{dataset_summary}

Return ONLY JSON in this format:
{{
  "suggestions": [
     "suggestion 1",
     "suggestion 2",
     "suggestion 3"
  ]
}}
"""
    raw = call_llama(prompt)
    parsed = _safe_json_from_response(raw)
    if isinstance(parsed, dict) and "suggestions" in parsed:
        return parsed
    return {
        "suggestions": [
            "Deduplicate records based on fuzzy matching on primary entity columns.",
            "Standardize phone numbers and email address formats.",
            "Impute or flag missing required fields across critical columns."
        ]
    }


def get_llm_status() -> Dict[str, Any]:
    """Return the active LLM provider and model name."""
    if GEMINI_API_KEY:
        return {
            "provider": "Google Gemini",
            "model": GEMINI_MODEL,
            "status": "connected",
            "mode": "cloud_fast"
        }
    return {
        "provider": "Ollama (Local)",
        "model": MODEL_NAME,
        "status": "fallback",
        "mode": "local"
    }


__all__ = [
    "call_llama",
    "call_llm",
    "call_gemini",
    "_safe_json_from_response",
    "ai_suggestions",
    "get_llm_status",
]
