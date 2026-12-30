"""Repo 3 dashboard for performance staff. Talks only to the Repo 3 API.

DEMO DATA ONLY: invented athletes and numbers, never real club data.
"""

import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.getenv("API_URL", "http://127.0.0.1:8003").rstrip("/")
TIMEOUT = 120  # analysing a session calls Repo 1 and Repo 2, which can be waking up

DECISION_ICONS = {
    "CLINICAL_REFERRAL_REQUIRED": "🔴",
    "MANUAL_REVIEW_REQUIRED": "🟣",
    "SCREENING_RECOMMENDED": "🟠",
    "MODIFIED_LOAD": "🟡",
    "BASELINE_BUILDING": "⚪",
    "CLEARED": "🟢",
}
DECISIONS = list(DECISION_ICONS)
ROLES = ["PERFORMANCE_COACH", "SPORTS_SCIENTIST", "HEAD_COACH", "PHYSIOTHERAPIST", "DOCTOR"]

st.set_page_config(page_title="Telemetry Agent Orchestrator", layout="wide")
st.error(
    "DEMO: invented athletes and data only. Not real club or player data.", icon="⚠️"
)
st.title("GPS Load Decisions")
st.caption(
    "Decision support for the planned training week. Strictly non-clinical: anything "
    "clinical goes to a physiotherapist or doctor, and every decision is hash-chained."
)


def api_get(path: str, **params):
    return httpx.get(f"{API_URL}{path}", params=params, timeout=TIMEOUT)


def api_post(path: str, body: dict):
    return httpx.post(f"{API_URL}{path}", json=body, timeout=TIMEOUT)


# Sidebar: pick a session and run the orchestrator.
with st.sidebar:
    st.header("Session")
    session_date = st.date_input("Session date", value=pd.Timestamp("2026-10-22")).isoformat()
    if st.button("Analyse session", type="primary"):
        with st.spinner("Checking GPS load, Repo 1 readiness and Repo 2 protocols..."):
            res = api_post("/analyze-session", {"session_date": session_date})
        if res.status_code == 200:
            st.success(f"Analysed {res.json()['athletes']} athletes.")
        else:
            st.error(res.json().get("detail", res.text))
    st.divider()
    if st.button("Verify audit chain"):
        v = api_get("/audit/verify").json()
        if v["ok"]:
            st.success(f"Chain intact: {v['records_checked']} records checked.")
        else:
            st.error(f"Chain broken at record {v['broken_at_id']}.")

# Latest decision per athlete for this session (overrides replace system calls).
try:
    audit = api_get("/audit", limit=500).json()
except httpx.HTTPError as exc:
    st.error(f"Could not reach the API at {API_URL}: {exc}")
    st.stop()

latest = {}
for row in sorted(audit, key=lambda r: r["id"]):
    if row["session_date"] == session_date:
        latest[row["athlete_id"]] = row

if not latest:
    st.info("No decisions for this date yet. Click **Analyse session** in the sidebar.")
    st.stop()

table = pd.DataFrame([
    {
        "Athlete": a,
        "Decision": f"{DECISION_ICONS.get(r['decision'], '')} {r['decision']}",
        "Decided by": r["payload"].get("staff_role", "SYSTEM"),
        "Record": r["id"],
    }
    for a, r in sorted(latest.items())
])
st.subheader(f"Decisions for {session_date}")
st.dataframe(table, hide_index=True)

# Detail per athlete.
for athlete_id, row in sorted(latest.items()):
    p = row["payload"]
    with st.expander(f"{DECISION_ICONS.get(row['decision'], '')} {athlete_id}: {row['decision']}"):
        if p.get("record_type") == "STAFF_OVERRIDE":
            st.markdown(
                f"**Staff override** by {p['staff_name']} ({p['staff_role']}). "
                f"Changed **{p['original_decision']}** to **{p['final_decision']}**."
            )
            st.markdown(f"**Reason:** {p['reason']}")
        else:
            st.markdown(f"**Action:** {p['action']}")
            c1, c2, c3 = st.columns(3)
            c1.metric("GPS load", p["load"]["decision"])
            c1.caption(f"{p['load']['meters_per_min']} m/min")
            for flag in p["load"]["flags"]:
                c1.caption(f"{flag['rule']}: {flag['detail']}")
            if p["readiness"]:
                c2.metric("Morning readiness (Repo 1)", p["readiness"]["status"])
                c2.caption(f"Score: {p['readiness']['readiness_score']}")
            else:
                c2.metric("Morning readiness (Repo 1)", "Unavailable")
            if p["protocol"]:
                c3.metric("Protocol (Repo 2)", p["protocol"]["status"])
                c3.caption("Cited: " + ", ".join(p["protocol"]["citations"]))
            else:
                c3.metric("Protocol (Repo 2)", "Not asked")
            if p["degraded_services"]:
                st.warning("Degraded: " + "; ".join(p["degraded_services"]))
        st.code(f"record {row['id']}  hash {row['record_hash']}")

# Staff override form.
st.subheader("Staff override")
st.caption("Staff can overrule the system, but their name, role and reason go into the audit chain. "
           "Only a physiotherapist or doctor can change a clinical referral.")
with st.form("override"):
    athlete = st.selectbox("Athlete", sorted(latest))
    c1, c2 = st.columns(2)
    staff_name = c1.text_input("Your name")
    staff_role = c2.selectbox("Your role", ROLES)
    new_decision = st.selectbox("New decision", DECISIONS)
    reason = st.text_area("Reason (at least 10 characters)")
    if st.form_submit_button("Submit override"):
        res = api_post(f"/audit/{latest[athlete]['id']}/override", {
            "staff_name": staff_name, "staff_role": staff_role,
            "new_decision": new_decision, "reason": reason,
        })
        if res.status_code == 200:
            st.success("Override recorded in the audit chain.")
            st.rerun()
        elif res.status_code == 403:
            st.error(res.json()["detail"])
        else:
            st.error(f"Not accepted: {res.text}")

# Export for Power BI or Tableau.
st.subheader("Export")
csv_res = api_get("/export/session-summary.csv", session_date=session_date)
st.download_button(
    "Download session summary (CSV for Power BI or Tableau)",
    data=csv_res.content,
    file_name=f"session-summary-{session_date}.csv",
    mime="text/csv",
)
