"""Tamper-evident audit chain for orchestrator decisions.

Every decision is saved with two hashes:
- prev_hash: the hash of the decision saved just before it
- record_hash: SHA-256 of (prev_hash + created_at + the decision itself)

If anyone edits or deletes an old row, every hash after it stops matching,
so verify_chain() reports exactly where the history was changed.
"""

import hashlib
import json
from datetime import datetime, timezone

GENESIS_HASH = "0" * 64  # the "previous hash" for the very first record


def _hash(prev_hash: str, created_at: str, payload_json: str) -> str:
    return hashlib.sha256(f"{prev_hash}|{created_at}|{payload_json}".encode()).hexdigest()


def append_decision(conn, record: dict) -> str:
    """Save one decision to orchestrator_audit_log and return its record_hash."""
    last = conn.execute(
        "SELECT record_hash FROM orchestrator_audit_log ORDER BY id DESC LIMIT 1"
    ).fetchone()
    prev_hash = last[0] if last else GENESIS_HASH
    created_at = datetime.now(timezone.utc).isoformat()
    payload_json = json.dumps(record, sort_keys=True)
    record_hash = _hash(prev_hash, created_at, payload_json)
    conn.execute(
        """INSERT INTO orchestrator_audit_log
           (created_at, session_date, athlete_id, decision, payload_json, prev_hash, record_hash)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (created_at, record["session_date"], record["athlete_id"],
         record["final_decision"], payload_json, prev_hash, record_hash),
    )
    conn.commit()
    return record_hash


def verify_chain(conn) -> dict:
    """Recompute every hash in order. Returns ok=True if nothing was changed."""
    rows = conn.execute(
        "SELECT id, created_at, payload_json, prev_hash, record_hash "
        "FROM orchestrator_audit_log ORDER BY id"
    ).fetchall()
    expected_prev = GENESIS_HASH
    for row_id, created_at, payload_json, prev_hash, record_hash in rows:
        if prev_hash != expected_prev or _hash(prev_hash, created_at, payload_json) != record_hash:
            return {"ok": False, "records_checked": len(rows), "broken_at_id": row_id}
        expected_prev = record_hash
    return {"ok": True, "records_checked": len(rows), "broken_at_id": None}
