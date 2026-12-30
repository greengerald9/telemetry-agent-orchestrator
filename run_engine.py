from app.storage.sqlite_store import SQLiteTelemetryStore
from app.engine.load_rules import assess_session

# DEMO DATA ONLY
store = SQLiteTelemetryStore("data/telemetry.db")
for session in store.sessions_for_date("2026-10-22"):
    baseline = store.athlete_baseline(session["athlete_id"], "2026-10-22")
    result = assess_session(session, baseline)
    print(result["athlete_id"], "->", result["decision"])
    for flag in result["flags"]:
        print("   ", flag["rule"], "|", flag["detail"])
