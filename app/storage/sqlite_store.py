"""SQLite storage layer for Repo 3.

Three tables:
- pod_assignments: which anonymous athlete wore which pod, per week
- telemetry_sessions: one row per pod per session, exactly as recorded
- orchestrator_audit_log: every decision the orchestrator makes (filled in later)
"""
import csv
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pod_assignments (
    week_start  TEXT NOT NULL,
    pod_id      TEXT NOT NULL,
    athlete_id  TEXT NOT NULL,
    PRIMARY KEY (week_start, pod_id)
);

CREATE TABLE IF NOT EXISTS telemetry_sessions (
    session_date            TEXT NOT NULL,
    session_type            TEXT NOT NULL,
    pod_id                  TEXT NOT NULL,
    duration_min            REAL NOT NULL,
    total_distance_km       REAL NOT NULL,
    hsr_m                   REAL NOT NULL,
    max_speed_ms            REAL NOT NULL,
    sprints                 INTEGER NOT NULL,
    accels                  INTEGER NOT NULL,
    decels                  INTEGER NOT NULL,
    step_balance_left_pct   REAL NOT NULL,
    step_balance_right_pct  REAL NOT NULL,
    PRIMARY KEY (session_date, pod_id)
);

CREATE TABLE IF NOT EXISTS orchestrator_audit_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    session_date  TEXT NOT NULL,
    athlete_id    TEXT NOT NULL,
    decision      TEXT NOT NULL,
    payload_json  TEXT NOT NULL,
    prev_hash     TEXT NOT NULL,
    record_hash   TEXT NOT NULL
);
"""

# Joins each session to the athlete who wore that pod during that week.
SESSIONS_WITH_ATHLETES = """
SELECT a.athlete_id,
       s.*,
       ROUND(s.total_distance_km * 1000.0 / s.duration_min, 1) AS meters_per_min,
       ABS(s.step_balance_left_pct - s.step_balance_right_pct) AS step_balance_diff_pct
FROM telemetry_sessions AS s
JOIN pod_assignments AS a
  ON a.pod_id = s.pod_id
 AND s.session_date >= a.week_start
 AND s.session_date <  DATE(a.week_start, '+7 days')
WHERE s.session_date = ?
ORDER BY a.athlete_id;
"""

# Each athlete's average load across all their earlier sessions (their own baseline).
ATHLETE_BASELINE = """
SELECT a.athlete_id,
       COUNT(*)              AS sessions_in_baseline,
       ROUND(AVG(s.hsr_m), 1)   AS hsr_baseline_m,
       ROUND(AVG(s.sprints), 1) AS sprints_baseline,
       ROUND(AVG(s.decels), 1)  AS decels_baseline
FROM telemetry_sessions AS s
JOIN pod_assignments AS a
  ON a.pod_id = s.pod_id
 AND s.session_date >= a.week_start
 AND s.session_date <  DATE(a.week_start, '+7 days')
WHERE a.athlete_id = ?
  AND s.session_date < ?
GROUP BY a.athlete_id;
"""


class SQLiteTelemetryStore:
    def __init__(self, db_path: str = "data/telemetry.db"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def load_pod_assignments(self, csv_path: str) -> int:
        with open(csv_path, newline="") as f:
            rows = list(csv.DictReader(f))
        self.conn.executemany(
            "INSERT OR REPLACE INTO pod_assignments VALUES (:week_start, :pod_id, :athlete_id)",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def load_sessions(self, csv_path: str) -> int:
        with open(csv_path, newline="") as f:
            rows = list(csv.DictReader(f))
        self.conn.executemany(
            """INSERT OR REPLACE INTO telemetry_sessions VALUES (
                :session_date, :session_type, :pod_id, :duration_min, :total_distance_km,
                :hsr_m, :max_speed_ms, :sprints, :accels, :decels,
                :step_balance_left_pct, :step_balance_right_pct)""",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def sessions_for_date(self, session_date: str) -> list[dict]:
        cur = self.conn.execute(SESSIONS_WITH_ATHLETES, (session_date,))
        return [dict(r) for r in cur.fetchall()]

    def athlete_baseline(self, athlete_id: str, before_date: str) -> dict | None:
        row = self.conn.execute(ATHLETE_BASELINE, (athlete_id, before_date)).fetchone()
        return dict(row) if row else None
