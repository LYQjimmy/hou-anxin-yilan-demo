"""Literal numeric port of frozen estimateForTicket plus an explicit adapter."""

import math

ESTIMATOR_SHA256 = "eb8214340e8f3f013df09c924c939cc9c807b3a5c94f1be07b210772ac39ee62"
ADAPTER_VERSION = "observed-state-to-legacy-1"


def effective_queue(clinic):
    patients = clinic["patients"]
    priority = [p for p in patients if p["status"] == "priority"]
    reported = sorted((p for p in patients if p["status"] == "reported"), key=lambda p: p["ticket"])
    overdue = sorted((p for p in patients if p["status"] == "overdue" and p.get("recheckedIn") is True), key=lambda p: p["ticket"])
    insertion = min(3, len(reported))
    return priority + reported[:insertion] + overdue + reported[insertion:]


def estimate(clinic, ticket):
    queue = effective_queue(clinic)
    patient = next((p for p in clinic["patients"] if p["ticket"] == ticket), None)
    queue_index = next((i for i, p in enumerate(queue) if p["ticket"] == ticket), -1)
    if patient is None or patient["status"] == "cancelled":
        ahead = len(queue)
    elif patient["status"] == "unreported":
        ahead = sum(p["ticket"] < ticket for p in queue)
    else:
        ahead = max(0, queue_index)
    unreported = sum(p["status"] == "unreported" and p["ticket"] < ticket for p in clinic["patients"])
    durations = clinic["recentDurations"]
    interval = sum(durations) / max(len(durations), 1) * .68 + clinic["baseServiceMinutes"] * .32
    expected = max(.5, interval * (ahead + .72) + unreported * .42 * interval
                   + (13 if clinic["paused"] else 0) - min(clinic["serviceElapsedMinutes"], interval * .98))
    spread = max(2, clinic["variability"] * math.sqrt(ahead + 1) * .9 + unreported * .75 + (5 if clinic["paused"] else 0))
    low_exact = max(.5, expected - spread)
    high_exact = max(low_exact + 1.5, expected + spread)
    low = max(1, math.floor(low_exact))
    return {"low": low, "high": max(low + 2, math.ceil(high_exact)), "expected": math.floor(expected * 10 + .5) / 10,
            "effectiveAhead": ahead, "unreportedAhead": unreported}


def observed_inputs(state, features):
    if len(state["rooms"]) != 1:
        raise ValueError("Frozen website baseline is single-room; do not silently adapt multi-room")
    patients = []
    for p in state["patients"].values():
        status = p["status"]
        rechecked = status == "waiting" and p["episode"] > 1
        if status == "waiting":
            status = "priority" if p["priority"] > 0 else "overdue" if rechecked else "reported"
        elif status in {"registered", "arrived"}:
            status = "unreported"
        elif status in {"left", "session_closed"}:
            status = "cancelled"
        patients.append({"ticket": p["ticket"], "status": status, "recheckedIn": rechecked})
    historical = features["historical_service_mean_minutes"]
    recent = [c["active_service_minutes"] for c in state["completions"][-6:]]
    return {"patients": patients, "baseServiceMinutes": historical,
            "recentDurations": recent or [historical] * 6,
            "serviceElapsedMinutes": features["current_service_elapsed_minutes"],
            "variability": math.sqrt(features["recent_service_variance_minutes2"] or 0) if recent else 2.0,
            "paused": features["known_paused"]}
