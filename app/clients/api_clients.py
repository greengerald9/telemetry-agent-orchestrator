"""Clients for the two live APIs this orchestrator calls.

- Repo 1 (readiness API): morning readiness decision.
- Repo 2 (governed RAG copilot): cited protocol guidance.

Every call has a timeout, measures latency, and writes one JSON log line.
A failed call never crashes the orchestrator: it returns ok=False instead.
"""

import json
import logging
import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

READINESS_API_URL = os.getenv(
    "READINESS_API_URL",
    "https://readiness-api.bravetree-4bbec2bc.westus2.azurecontainerapps.io",
)
RAG_API_URL = os.getenv(
    "RAG_API_URL",
    "https://rag-copilot-api.bravetree-4bbec2bc.westus2.azurecontainerapps.io",
)
# Repo 1 is a quick rules check. Repo 2 runs search plus an LLM answer,
# and can take 30+ seconds when it wakes from a cold start, so it gets longer.
TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "10"))
RAG_TIMEOUT_SECONDS = float(os.getenv("RAG_TIMEOUT_SECONDS", "60"))

logger = logging.getLogger("orchestrator.clients")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def _post(service: str, url: str, payload: dict, timeout: float) -> dict:
    """POST JSON, time it, log it, and never raise."""
    start = time.perf_counter()
    result = {"service": service, "ok": False, "status_code": None, "data": None, "error": None}
    try:
        response = httpx.post(url, json=payload, timeout=timeout)
        result["status_code"] = response.status_code
        response.raise_for_status()
        result["data"] = response.json()
        result["ok"] = True
    except httpx.TimeoutException:
        result["error"] = "timeout"
    except httpx.HTTPError as exc:
        result["error"] = type(exc).__name__
    result["latency_ms"] = round((time.perf_counter() - start) * 1000, 1)
    logger.info(json.dumps({
        "event": "api_call",
        "service": service,
        "ok": result["ok"],
        "status_code": result["status_code"],
        "latency_ms": result["latency_ms"],
        "error": result["error"],
    }))
    return result


def evaluate_readiness(checkin: dict, timeout: float = TIMEOUT_SECONDS) -> dict:
    """Send one morning check-in to Repo 1."""
    payload = {
        "athlete_id": checkin["athlete_id"],
        "hrv_ms": float(checkin["hrv_ms"]),
        "resting_hr_bpm": float(checkin["resting_hr_bpm"]),
        "sleep_hours": float(checkin["sleep_hours"]),
        "movement_screen_score": int(checkin["movement_screen_score"]),
        "pain_reported": str(checkin["pain_reported"]).strip().lower() == "true",
    }
    return _post("readiness_api", f"{READINESS_API_URL}/v1/readiness/evaluate", payload, timeout)


def ask_protocol(question: str, timeout: float = RAG_TIMEOUT_SECONDS) -> dict:
    """Ask Repo 2 for cited protocol guidance."""
    return _post("rag_copilot_api", f"{RAG_API_URL}/ask", {"question": question}, timeout)
