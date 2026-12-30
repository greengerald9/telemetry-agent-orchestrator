"""Repo 3 web API: governed GPS load decisions for performance staff.

Endpoints:
- GET  /health                        service status and versions
- POST /analyze-session               run the orchestrator for one session date
- GET  /athletes/{athlete_id}/baseline  an athlete's own rolling baseline
- GET  /audit                         recent decisions from the audit chain
- GET  /audit/verify                  check nobody has altered the history
- POST /audit/{record_id}/override    staff override, with name, role and reason
- GET  /export/session-summary.csv    latest decision per athlete, for Power BI or Tableau

DEMO DATA ONLY in the public version.
"""

import csv
import io
import json
import os
from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.engine.load_rules import RULESET_VERSION
from app.governance.audit_chain import append_decision, verify_chain
from app.orchestrator.orchestrator import ORCHESTRATOR_VERSION, analyze_session_date, load_checkins
from app.storage.sqlite_store import SQLiteTelemetryStore

DB_PATH = os.getenv("DB_PATH", "data/telemetry.db")
CHECKINS_PATH = os.getenv("CHECKINS_PATH", "data/demo_checkins.csv")

DEMO_FILES = [
    ("data/demo_history_assignments.csv", "data/demo_history_sessions.csv"),
    ("data/demo_pod_assignments.csv", "data/demo_matchday_2026-10-22.csv"),
]

Decision = Literal[
    "CLINICAL_REFERRAL_REQUIRED", "MANUAL_REVIEW_REQUIRED", "SCREENING_RECOMMENDED",
    "MODIFIED_LOAD", "BASELINE_BUILDING", "CLEARED",
]
StaffRole = Literal[
    "PERFORMANCE_COACH", "SPORTS_SCIENTIST", "HEAD_COACH", "PHYSIOTHERAPIST", "DOCTOR",
]
# Only clinicians can change a clinical referral. Performance staff cannot.
CLINICAL_ROLES = {"PHYSIOTHERAPIST", "DOCTOR"}


class AnalyzeRequest(BaseModel):
    session_date: date


class OverrideRequest(BaseModel):
    staff_name: str = Field(min_length=2, max_length=80)
    staff_role: StaffRole
    new_decision: Decision
    reason: str = Field(min_length=10, max_length=500)


def seed_demo_data(store: SQLiteTelemetryStore) -> None:
    """Load the demo CSVs if the database is empty (for example on a fresh cloud container)."""
    count = store.conn.execute("SELECT COUNT(*) FROM telemetry_sessions").fetchone()[0]
    if count == 0:
        for assignments, sessions in DEMO_FILES:
            store.load_pod_assignments(assignments)
            store.load_sessions(sessions)


def _audit_row(row) -> dict:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "session_date": row["session_date"],
        "athlete_id": row["athlete_id"],
        "decision": row["decision"],
        "record_hash": row["record_hash"],
        "prev_hash": row["prev_hash"],
        "payload": json.loads(row["payload_json"]),
    }


def create_app(store: SQLiteTelemetryStore | None = None) -> FastAPI:
    store = store or SQLiteTelemetryStore(DB_PATH)
    seed_demo_data(store)
    app = FastAPI(title="Telemetry Agent Orchestrator", version=ORCHESTRATOR_VERSION)

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "service": "telemetry-agent-orchestrator",
            "versions": {"orchestrator": ORCHESTRATOR_VERSION, "load_rules": RULESET_VERSION},
            "data_mode": "DEMO",
        }

    @app.post("/analyze-session")
    def analyze_session(req: AnalyzeRequest) -> dict:
        session_date = req.session_date.isoformat()
        if not store.sessions_for_date(session_date):
            raise HTTPException(404, f"No sessions found for {session_date}.")
        results = analyze_session_date(store, session_date, load_checkins(CHECKINS_PATH))
        return {"session_date": session_date, "athletes": len(results), "results": results}

    @app.get("/athletes/{athlete_id}/baseline")
    def athlete_baseline(athlete_id: str, before: date = Query(...)) -> dict:
        baseline = store.athlete_baseline(athlete_id, before.isoformat())
        if baseline is None:
            raise HTTPException(404, f"No sessions for {athlete_id} before {before}.")
        return baseline

    @app.get("/audit")
    def audit(limit: int = Query(50, ge=1, le=500)) -> list[dict]:
        rows = store.conn.execute(
            "SELECT * FROM orchestrator_audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_audit_row(r) for r in rows]

    @app.get("/audit/verify")
    def audit_verify() -> dict:
        return verify_chain(store.conn)

    @app.post("/audit/{record_id}/override")
    def override(record_id: int, req: OverrideRequest) -> dict:
        row = store.conn.execute(
            "SELECT * FROM orchestrator_audit_log WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, f"No decision with id {record_id}.")
        if row["decision"] == "CLINICAL_REFERRAL_REQUIRED" and req.staff_role not in CLINICAL_ROLES:
            raise HTTPException(
                403, "Only a physiotherapist or doctor can change a clinical referral."
            )
        record = {
            "record_type": "STAFF_OVERRIDE",
            "athlete_id": row["athlete_id"],
            "session_date": row["session_date"],
            "final_decision": req.new_decision,
            "overrides_record_id": record_id,
            "original_decision": row["decision"],
            "staff_name": req.staff_name,
            "staff_role": req.staff_role,
            "reason": req.reason,
        }
        record["record_hash"] = append_decision(store.conn, record)
        return record

    @app.get("/export/session-summary.csv")
    def export_session_summary(session_date: date = Query(...)) -> StreamingResponse:
        rows = store.conn.execute(
            "SELECT * FROM orchestrator_audit_log WHERE session_date = ? ORDER BY id",
            (session_date.isoformat(),),
        ).fetchall()
        latest = {}  # the newest record per athlete wins (so overrides replace system calls)
        for r in rows:
            latest[r["athlete_id"]] = r
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["athlete_id", "session_date", "final_decision", "decided_by",
                         "created_at", "record_hash"])
        for athlete_id in sorted(latest):
            r = latest[athlete_id]
            payload = json.loads(r["payload_json"])
            decided_by = payload.get("staff_role", "SYSTEM")
            writer.writerow([athlete_id, r["session_date"], r["decision"], decided_by,
                             r["created_at"], r["record_hash"]])
        return StreamingResponse(
            iter([out.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=session-summary.csv"},
        )

    return app


app = create_app()
