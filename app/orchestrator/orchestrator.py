"""The orchestrator: one governed decision per athlete per session.

For each athlete it combines three sources:
1. Repo 3 load engine  -> GPS load decision (this repo)
2. Repo 1 readiness API -> morning readiness decision
3. Repo 2 RAG copilot   -> cited protocol action

Then it saves the combined decision to the tamper-evident audit chain.
Safety rules:
- Clinical always wins. If Repo 1 or Repo 2 says CLINICAL_REFERRAL_REQUIRED,
  the performance plan is paused and no training advice is given.
- Fail safe. If a service is down, an athlete is never CLEARED by default.
"""

import csv
import time

from app.clients.api_clients import ask_protocol, evaluate_readiness
from app.engine.load_rules import RULESET_VERSION, assess_session
from app.governance.audit_chain import append_decision

ORCHESTRATOR_VERSION = "orch-v1.0"

# Most cautious first. The final decision is the first one that applies.
FINAL_PRIORITY = [
    "CLINICAL_REFERRAL_REQUIRED",
    "MANUAL_REVIEW_REQUIRED",
    "SCREENING_RECOMMENDED",
    "MODIFIED_LOAD",
    "BASELINE_BUILDING",
    "CLEARED",
]

# Which protocol question to send to Repo 2 for each load rule.
# Worded with no clinical words so Repo 2 returns performance guidance.
QUESTION_FOR_RULE = {
    "RULE_MOVE_001_STEP_BALANCE": "What is the action for a step balance gap?",
    "RULE_LOAD_001_DECEL_SPIKE": "What is the action for a deceleration spike?",
    "RULE_LOAD_002_HSR_SPIKE": "What is the action for a high-speed running or sprint spike?",
    "RULE_LOAD_003_SPRINT_SPIKE": "What is the action for a high-speed running or sprint spike?",
}
CLEARED_QUESTION = "What is the action when cleared after load review?"
CLINICAL_ACTION = "Refer to a qualified clinician. Performance plan paused until cleared."


def load_checkins(csv_path: str) -> dict:
    """Read morning check-ins into {athlete_id: row}."""
    with open(csv_path, newline="") as f:
        return {row["athlete_id"]: row for row in csv.DictReader(f)}


def _pick_question(load_result: dict) -> str | None:
    if load_result["decision"] == "BASELINE_BUILDING":
        return None
    for flag in load_result["flags"]:
        if flag["rule"] in QUESTION_FOR_RULE:
            return QUESTION_FOR_RULE[flag["rule"]]
    return CLEARED_QUESTION


def analyze_athlete(session: dict, baseline: dict | None, checkin: dict | None) -> dict:
    start = time.perf_counter()
    decisions = set()
    degraded = []

    # 1. GPS load decision (local, always available).
    load = assess_session(session, baseline)
    decisions.add(load["decision"])

    # 2. Morning readiness from Repo 1.
    readiness = None
    if checkin is None:
        degraded.append("readiness_api: no check-in")
    else:
        r = evaluate_readiness(checkin)
        if r["ok"]:
            readiness = r["data"]
            if readiness["status"] == "CLINICAL_REFERRAL_REQUIRED":
                decisions.add("CLINICAL_REFERRAL_REQUIRED")
            elif readiness["status"] == "MODIFIED":
                decisions.add("MODIFIED_LOAD")
        else:
            degraded.append(f"readiness_api: {r['error']}")

    # 3. Cited protocol action from Repo 2 (skipped if clinical: fail closed).
    protocol = None
    if "CLINICAL_REFERRAL_REQUIRED" not in decisions:
        question = _pick_question(load)
        if question:
            p = ask_protocol(question)
            if p["ok"]:
                protocol = {
                    "question": question,
                    "status": p["data"]["status"],
                    "answer": p["data"]["answer"],
                    "citations": [c["chunk_id"] for c in p["data"]["citations"]],
                    "audit_hash": p["data"]["audit_hash"],
                }
                if p["data"]["status"] == "CLINICAL_REFERRAL_REQUIRED":
                    decisions.add("CLINICAL_REFERRAL_REQUIRED")
            else:
                degraded.append(f"rag_copilot_api: {p['error']}")

    # Fail safe: never clear an athlete when a source is missing.
    if degraded and decisions <= {"CLEARED", "BASELINE_BUILDING"}:
        decisions.add("MANUAL_REVIEW_REQUIRED")

    final = next(d for d in FINAL_PRIORITY if d in decisions)
    if final == "CLINICAL_REFERRAL_REQUIRED":
        action = CLINICAL_ACTION
    elif protocol:
        action = protocol["answer"]
    else:
        action = "No protocol guidance available. Coach to review manually."

    record = {
        "athlete_id": session["athlete_id"],
        "session_date": session["session_date"],
        "final_decision": final,
        "action": action,
        "load": {"decision": load["decision"], "flags": load["flags"],
                 "meters_per_min": load["meters_per_min"]},
        "readiness": None if readiness is None else {
            "status": readiness["status"],
            "readiness_score": readiness["readiness_score"],
            "triggered_rules": readiness["triggered_rules"],
            "audit_hash": readiness["audit_hash"],
        },
        "protocol": protocol,
        "degraded_services": degraded,
        "versions": {"orchestrator": ORCHESTRATOR_VERSION, "load_rules": RULESET_VERSION},
        "latency_ms": round((time.perf_counter() - start) * 1000, 1),
    }
    return record


def analyze_session_date(store, session_date: str, checkins: dict) -> list[dict]:
    """Analyze every athlete for one session date and save each to the audit chain."""
    results = []
    for session in store.sessions_for_date(session_date):
        baseline = store.athlete_baseline(session["athlete_id"], session_date)
        record = analyze_athlete(session, baseline, checkins.get(session["athlete_id"]))
        record["record_hash"] = append_decision(store.conn, record)
        results.append(record)
    return results
