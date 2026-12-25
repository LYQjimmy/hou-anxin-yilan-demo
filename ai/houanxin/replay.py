"""Rebuild event-sourced state. Never infer status from ticket magnitude."""

from copy import deepcopy
from datetime import datetime
from typing import Any, Iterable

from .schemas import Event, STATUSES, TERMINAL, aware, parse_time


def empty_state() -> dict[str, Any]:
    return {"data_origin": "synthetic", "session": {}, "patients": {}, "rooms": {}, "doctors": {},
            "completions": [], "last_sequence": 0}


def apply_event(state: dict[str, Any], event: Event) -> None:
    payload = deepcopy(event.event_payload)
    if "session" in payload:
        state["session"] = payload["session"]
    for name in ("patient", "room", "doctor"):
        if name in payload:
            entity = payload[name]
            key = {"patient": "encounter_id", "room": "room_id", "doctor": "doctor_id"}[name]
            state[{"patient": "patients", "room": "rooms", "doctor": "doctors"}[name]][entity[key]] = entity
    state["completions"].extend(payload.get("completions", []))
    state["last_sequence"] = event.event_sequence


def validate_state(state: dict[str, Any]) -> None:
    occupied = []
    for room in state["rooms"].values():
        encounter = room["encounter_id"]
        if encounter is not None:
            occupied.append(encounter)
            if state["patients"][encounter]["status"] not in {"called", "in_service"}:
                raise ValueError("Room contains a patient outside service")
    if len(occupied) != len(set(occupied)):
        raise ValueError("Patient occupies multiple rooms")
    for patient in state["patients"].values():
        if patient["status"] not in STATUSES:
            raise ValueError("Unknown patient state")
        if patient["status"] in {"called", "in_service"} and patient["encounter_id"] not in occupied:
            raise ValueError("Active patient has no room")
        if patient["status"] in TERMINAL and patient["encounter_id"] in occupied:
            raise ValueError("Terminal patient is still occupying a room")
        if patient["status"] == "completed" and patient["service_ended_at"] is None:
            raise ValueError("Completed without a service end")
        if patient["status"] in {"cancelled", "left", "session_closed"} and patient["service_ended_at"] is not None:
            raise ValueError("Cancellation/closure is not completion")


def ordered_events(events: Iterable[Event | dict[str, Any]]) -> list[Event]:
    ordered = sorted((e if isinstance(e, Event) else Event(**e) for e in events), key=lambda e: e.event_sequence)
    identity = None
    previous_time = None
    for index, event in enumerate(ordered, 1):
        current_identity = (event.run_id, event.scenario_id, event.session_id)
        if identity is not None and identity != current_identity:
            raise ValueError("Mixed runs/sessions must be replayed separately")
        identity = current_identity
        occurred = parse_time(event.occurred_at)
        if event.event_sequence != index or (previous_time and occurred < previous_time):
            raise ValueError("Missing/duplicate event or non-causal event order")
        previous_time = occurred
    return ordered


def replay(events: Iterable[Event | dict[str, Any]], *, as_of: datetime | None = None,
           knowledge: bool = False) -> dict[str, Any]:
    """Knowledge replay buffers out-of-order receipts until a contiguous prefix exists.

    This deliberately returns stale but internally consistent state, not an oracle
    reconstruction of messages that the receiver has not seen yet.
    """
    cutoff = aware(as_of) if as_of is not None else None
    if knowledge and cutoff is None:
        raise ValueError("Knowledge replay requires as_of")
    state = empty_state()
    for event in ordered_events(events):
        if cutoff is not None and (parse_time(event.occurred_at) > cutoff or
                                   (knowledge and parse_time(event.recorded_at) > cutoff)):
            break
        apply_event(state, event)
        validate_state(state)
    return state


def effective_queue(state: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted((p for p in state["patients"].values() if p["status"] == "waiting"),
                  key=lambda p: (-p["priority"], p["queue_sequence"], p["encounter_id"]))
