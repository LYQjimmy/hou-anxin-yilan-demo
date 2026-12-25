"""Point-in-time feature snapshots and separately joined future outcome labels."""

from datetime import datetime, timedelta
import statistics
from typing import Any, Iterable

from .replay import effective_queue, ordered_events, replay
from .schemas import Event, aware, parse_time, stamp

FEATURE_NAMES = (
    "effective_waiting_count", "effective_ahead", "checked_in_count", "unreported_count",
    "overdue_count", "recent_service_mean_minutes", "recent_service_variance_minutes2",
    "historical_service_mean_minutes", "session_period", "department", "doctor_id",
    "current_service_elapsed_minutes", "known_paused", "known_delay_minutes", "available_rooms", "session_load",
)


def snapshot(events: Iterable[Event | dict[str, Any]], encounter_id: str, as_of: datetime) -> dict[str, Any]:
    as_of = aware(as_of)
    state = replay(events, as_of=as_of, knowledge=True)
    return snapshot_from_state(state, encounter_id, as_of)


def snapshot_from_state(state: dict[str, Any], encounter_id: str, as_of: datetime) -> dict[str, Any]:
    """Extract the original 16 features from an already received/replayed state.

    Callers must supply only a contiguous received prefix. The public snapshot()
    remains the reference implementation; Phase 2 tests verify batch parity.
    """
    as_of = aware(as_of)
    patient = state["patients"].get(encounter_id)
    if patient is None:
        raise ValueError("Encounter is not known at prediction time")
    queue = effective_queue(state)
    ahead = next((index for index, item in enumerate(queue) if item["encounter_id"] == encounter_id), None)
    patients = list(state["patients"].values())
    rooms = list(state["rooms"].values())
    doctors = sorted({r["doctor_id"] for r in rooms})
    recent = [c["active_service_minutes"] for c in state["completions"][-6:]]
    elapsed = []
    for room in rooms:
        if room["encounter_id"] is not None:
            seconds = room["active_service_seconds"]
            if room["last_resumed_at"] is not None:
                seconds += max(0, (as_of - parse_time(room["last_resumed_at"])).total_seconds())
            elapsed.append(seconds / 60)
    features = dict(zip(FEATURE_NAMES, (
        len(queue), ahead, sum(p["status"] in {"waiting", "called", "in_service"} for p in patients),
        sum(p["status"] in {"registered", "arrived"} for p in patients),
        sum(p["status"] == "overdue" for p in patients),
        statistics.mean(recent) if recent else None, statistics.pvariance(recent) if recent else None,
        statistics.mean(state["doctors"][d]["historical_mean_minutes"] for d in doctors) if doctors else None,
        state["session"]["period"], state["session"]["department"], "|".join(doctors),
        min(elapsed) if elapsed else 0.0, any(r["paused"] for r in rooms),
        state["session"]["known_delay_minutes"],
        sum(not r["paused"] and r["encounter_id"] is None for r in rooms)
        if state["session"]["opened"] and not state["session"]["closed"] else 0,
        len(queue) + len(elapsed),
    )))
    return {"features": features, "episode": patient["episode"], "status": patient["status"],
            "known_event_sequence": state["last_sequence"], "as_of": stamp(as_of)}


def training_row(events: Iterable[Event | dict[str, Any]], encounter_id: str,
                 as_of: datetime, observed_until: datetime) -> dict[str, Any]:
    ordered = ordered_events(events)
    if not ordered:
        raise ValueError("Event history is required")
    as_of, observed_until = aware(as_of), aware(observed_until)
    if observed_until < as_of:
        raise ValueError("Outcome observation cannot precede prediction")
    visible = snapshot(ordered, encounter_id, as_of)
    episode = visible["episode"]
    # Only this queue episode's call is a target; a later recall must not hide a stale snapshot.
    calls = [e for e in ordered if e.encounter_id == encounter_id and e.event_type == "CALLED"
             and e.event_payload["patient"]["episode"] == episode]
    call = calls[0] if calls else None
    status = "not_observed"
    wait, called_at = None, None
    observed = False
    if visible["status"] != "waiting":
        status = "not_waiting_at_prediction"
    elif call is not None and parse_time(call.recorded_at) <= observed_until and parse_time(call.occurred_at) < as_of:
        status = "already_called_before_snapshot"
    elif call is not None and parse_time(call.recorded_at) <= observed_until:
        observed = True
        called_at = call.occurred_at
        wait = (parse_time(called_at) - as_of).total_seconds() / 60
        status = "observed"
    else:
        terminal = next((e for e in ordered if e.encounter_id == encounter_id
                         and e.event_type in {"CANCELLED", "DEPARTED", "WAITING_ENDED"}
                         and as_of <= parse_time(e.occurred_at) <= observed_until
                         and parse_time(e.recorded_at) <= observed_until), None)
        if terminal is not None:
            status = {"CANCELLED": "cancelled", "DEPARTED": "left", "WAITING_ENDED": "session_closed"}[terminal.event_type]
    first = ordered[0]
    return {
        "schema_version": "1.0", "data_origin": "synthetic",
        "metadata": {"run_id": first.run_id, "scenario_id": first.scenario_id,
                     "session_id": first.session_id, "encounter_id": encounter_id,
                     "queue_episode": episode, "prediction_at": stamp(as_of),
                     "known_event_sequence": visible["known_event_sequence"],
                     "status_at_prediction": visible["status"], "observed_until": stamp(observed_until)},
        "features": visible["features"],
        "target": {"next_called_at": called_at, "remaining_wait_minutes": wait,
                   "outcome_observed": observed, "outcome_status": status},
        "eligible_for_training": observed and visible["status"] == "waiting",
    }


def generate_rows(events: Iterable[Event | dict[str, Any]], observed_until: datetime,
                  interval_seconds: int = 60) -> list[dict[str, Any]]:
    if not isinstance(interval_seconds, int) or interval_seconds <= 0:
        raise ValueError("Positive snapshot interval required")
    ordered = ordered_events(events)
    if not ordered:
        return []
    observed_until = aware(observed_until)
    moment = parse_time(ordered[0].occurred_at)
    # Event receipt instants plus a fixed grid: both are independent of the eventual label.
    moments = {parse_time(e.recorded_at) for e in ordered if parse_time(e.recorded_at) <= observed_until}
    while moment <= observed_until:
        moments.add(moment)
        moment += timedelta(seconds=interval_seconds)
    rows = []
    for moment in sorted(moments):
        state = replay(ordered, as_of=moment, knowledge=True)
        for patient in effective_queue(state):
            rows.append(training_row(ordered, patient["encounter_id"], moment, observed_until))
    return rows


