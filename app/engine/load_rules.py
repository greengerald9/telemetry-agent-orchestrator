"""Load engine: plain Python rules that turn GPS numbers into a performance decision.

Non-clinical by design. These rules never diagnose anything. Pain or injury
notes are handled later by Repo 2's fail-closed clinical gate.
"""

RULESET_VERSION = "load-v1.0"

SPIKE_THRESHOLD_PCT = 30.0      # 30% or more above the athlete's own baseline
STEP_BALANCE_THRESHOLD_PCT = 4.0  # left/right gap of 4 points or more
MIN_BASELINE_SESSIONS = 2         # need at least 2 earlier sessions to judge a spike

# Most cautious decision first. The final decision is the first one that applies.
DECISION_PRIORITY = ["SCREENING_RECOMMENDED", "MODIFIED_LOAD", "BASELINE_BUILDING", "CLEARED"]

SPIKE_CHECKS = [
    ("RULE_LOAD_001_DECEL_SPIKE", "decels", "decels_baseline"),
    ("RULE_LOAD_002_HSR_SPIKE", "hsr_m", "hsr_baseline_m"),
    ("RULE_LOAD_003_SPRINT_SPIKE", "sprints", "sprints_baseline"),
]


def pct_change(value: float, baseline: float) -> float:
    return round((value - baseline) / baseline * 100, 1)


def assess_session(session: dict, baseline: dict | None) -> dict:
    flags = []
    decisions = set()

    # 1. Spikes against the athlete's own normal (only if we have enough history).
    if baseline is None or baseline["sessions_in_baseline"] < MIN_BASELINE_SESSIONS:
        flags.append({"rule": "RULE_DATA_001_BASELINE_BUILDING",
                      "detail": "Not enough earlier sessions to judge spikes yet."})
        decisions.add("BASELINE_BUILDING")
    else:
        for rule, metric, base_key in SPIKE_CHECKS:
            change = pct_change(session[metric], baseline[base_key])
            if change >= SPIKE_THRESHOLD_PCT:
                flags.append({"rule": rule,
                              "detail": f"{metric} {session[metric]} is {change}% above baseline {baseline[base_key]}."})
                decisions.add("MODIFIED_LOAD")

    # 2. Step balance: a mechanical running metric, never a diagnosis.
    if session["step_balance_diff_pct"] >= STEP_BALANCE_THRESHOLD_PCT:
        flags.append({"rule": "RULE_MOVE_001_STEP_BALANCE",
                      "detail": f"Left/right step gap of {session['step_balance_diff_pct']}% "
                                "(non-clinical movement screen recommended)."})
        decisions.add("SCREENING_RECOMMENDED")

    if not decisions:
        decisions.add("CLEARED")
    decision = next(d for d in DECISION_PRIORITY if d in decisions)

    return {
        "athlete_id": session["athlete_id"],
        "session_date": session["session_date"],
        "decision": decision,
        "flags": flags,
        "meters_per_min": session["meters_per_min"],
        "ruleset_version": RULESET_VERSION,
    }
