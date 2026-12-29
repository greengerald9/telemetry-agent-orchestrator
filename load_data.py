from app.storage.sqlite_store import SQLiteTelemetryStore

# DEMO DATA ONLY: invented numbers, no real player data.
store = SQLiteTelemetryStore("data/telemetry.db")
print("Pod assignments loaded:", store.load_pod_assignments("data/demo_pod_assignments.csv"))
print("Sessions loaded:", store.load_sessions("data/demo_matchday_2026-10-22.csv"))
print()
for row in store.sessions_for_date("2026-10-22"):
    print(
        row["athlete_id"], row["pod_id"],
        f"{row['meters_per_min']} m/min",
        f"HSR {row['hsr_m']} m",
        f"decels {row['decels']}",
        f"step diff {row['step_balance_diff_pct']}%",
    )
print()
print("ATH-01 baseline before matchday:", store.athlete_baseline("ATH-01", "2026-10-22"))
