from app.storage.sqlite_store import SQLiteTelemetryStore
from app.orchestrator.orchestrator import analyze_session_date, load_checkins
from app.governance.audit_chain import verify_chain

# DEMO DATA ONLY
store = SQLiteTelemetryStore("data/telemetry.db")
checkins = load_checkins("data/demo_checkins.csv")

for r in analyze_session_date(store, "2026-10-22", checkins):
    print()
    print(r["athlete_id"], "->", r["final_decision"], f"({r['latency_ms']} ms)")
    print("   Load:     ", r["load"]["decision"])
    print("   Readiness:", r["readiness"]["status"] if r["readiness"] else "unavailable")
    if r["protocol"]:
        print("   Protocol: ", r["protocol"]["status"], r["protocol"]["citations"][:1])
    print("   Action:   ", r["action"][:110])
    print("   Hash:     ", r["record_hash"][:16] + "...")

print()
print("Audit chain:", verify_chain(store.conn))
