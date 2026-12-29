from app.storage.sqlite_store import SQLiteTelemetryStore

# DEMO DATA ONLY: three earlier weeks with the 3 pods rotating around a 6-player squad.
store = SQLiteTelemetryStore("data/telemetry.db")
print("History assignments loaded:", store.load_pod_assignments("data/demo_history_assignments.csv"))
print("History sessions loaded:", store.load_sessions("data/demo_history_sessions.csv"))
print()
today = {row["athlete_id"]: row for row in store.sessions_for_date("2026-10-22")}
for athlete_id in ["ATH-01", "ATH-02", "ATH-03"]:
    base = store.athlete_baseline(athlete_id, "2026-10-22")
    now = today[athlete_id]
    print(
        athlete_id,
        f"baseline from {base['sessions_in_baseline']} sessions:",
        f"HSR {base['hsr_baseline_m']} m, decels {base['decels_baseline']}",
        f"| matchday: HSR {now['hsr_m']} m, decels {now['decels']}",
    )
