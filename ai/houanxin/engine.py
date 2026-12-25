"""Independent discrete-event ground truth; standard library only, no predictor."""

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import heapq
import math
import random
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from .replay import apply_event, effective_queue, empty_state, validate_state
from .schemas import Action, Event, PatientPlan, Scenario, TERMINAL, aware, stamp


class Simulation:
    def __init__(self, scenario: Scenario, seed: int):
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("An explicit integer seed is required")
        self.scenario = deepcopy(scenario)
        self.seed = seed
        self.run_id = scenario.run_id(seed)
        self._events: list[Event] = []
        self._state = empty_state()
        self._heap: list[tuple[datetime, int, int, str, Any]] = []
        self._schedule_sequence = 0
        self._dispatch_pending: set[datetime] = set()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._plans = {p.encounter_id: p for p in scenario.patients}
        self._doctors = {d.doctor_id: d for d in scenario.session.doctors}
        self._rng = {d: random.Random(int.from_bytes(hashlib.sha256(
            f"{seed}:{scenario.session.session_id}:{d}".encode()).digest(), "big")) for d in self._doctors}
        self.commands = list(deepcopy(scenario.actions))
        times = [aware(scenario.session.scheduled_start) - timedelta(seconds=1)]
        times.extend(aware(p.arrived_at) for p in scenario.patients if p.arrived_at is not None)
        times.extend(aware(a.at) for a in scenario.actions)
        self.now = min(times)
        session = scenario.session
        self._emit("RUN_STARTED", {"session": {
            "clinic_id": session.clinic_id, "department": session.department,
            "session_id": session.session_id, "period": session.period,
            "room_count": session.room_count, "scheduled_start": stamp(session.scheduled_start),
            "actual_start": None, "opened": False, "closed": False,
            "known_delay_minutes": 0.0,
        }})
        for doctor in session.doctors:
            # Distribution parameters and future sampled durations are NOT observable.
            self._emit("DOCTOR_CONFIGURED", {"doctor": {
                "doctor_id": doctor.doctor_id, "historical_mean_minutes": doctor.historical_mean_minutes,
            }})
        for index, doctor_id in enumerate(session.room_doctor_ids, 1):
            self._emit("ROOM_CONFIGURED", {"room": {
                "room_id": f"room-{index}", "doctor_id": doctor_id, "paused": False,
                "encounter_id": None, "active_service_seconds": 0.0, "last_resumed_at": None,
            }})
        for patient in scenario.patients:
            if patient.registration_type == "appointment":
                self._register(patient)
            else:
                if patient.arrived_at is None:
                    raise ValueError("Walk-in registration requires an arrival time")
                self._schedule(patient.arrived_at, "register", patient.encounter_id, phase=-1)
            if patient.arrived_at is not None:
                self._schedule(patient.arrived_at, "arrive", patient.encounter_id)
            if patient.check_in_at is not None:
                self._schedule(patient.check_in_at, "check_in", patient.encounter_id)
        self._schedule(session.actual_start, "open")
        for action in scenario.actions:
            self._schedule(action.at, "action", deepcopy(action))

    @property
    def events(self) -> tuple[Event, ...]:
        return tuple(deepcopy(self._events))

    @property
    def state(self) -> dict[str, Any]:
        return deepcopy(self._state)

    def _emit(self, kind: str, payload: dict[str, Any], encounter_id: str | None = None) -> None:
        sequence = len(self._events) + 1
        delay = dict(self.scenario.session.event_delays).get(kind, self.scenario.session.transmission_delay_seconds)
        event = Event(self.run_id, self.scenario.scenario_id, self.scenario.session.session_id,
                      encounter_id, str(uuid5(NAMESPACE_URL, f"houanxin:{self.run_id}:{sequence}")),
                      kind, stamp(self.now), stamp(self.now + timedelta(seconds=delay)), sequence, deepcopy(payload))
        apply_event(self._state, event)
        validate_state(self._state)
        self._events.append(event)

    def _schedule(self, at: datetime, operation: str, payload: Any = None, *, phase: int = 0) -> None:
        at = aware(at)
        if at < self.now:
            raise ValueError("Cannot schedule an event in the past")
        self._schedule_sequence += 1
        heapq.heappush(self._heap, (at, phase, self._schedule_sequence, operation, payload))

    def schedule_action(self, action: Action) -> None:
        self._schedule(action.at, "action", deepcopy(action))
        self.commands.append(deepcopy(action))

    def _request_dispatch(self) -> None:
        if self.now not in self._dispatch_pending:
            self._dispatch_pending.add(self.now)
            self._schedule(self.now, "dispatch", phase=9)

    def advance_to(self, until: datetime) -> None:
        until = aware(until)
        if until < self.now:
            raise ValueError("Simulation time cannot move backwards")
        while self._heap and self._heap[0][0] <= until:
            self.now, _, _, operation, payload = heapq.heappop(self._heap)
            self._handle(operation, payload)
        self.now = until

    def run(self) -> None:
        while self._heap:
            self.advance_to(self._heap[0][0])
        # Drain the observation horizon too, without consulting the system clock.
        if self._events:
            from .schemas import parse_time
            self.now = max(self.now, max(parse_time(e.recorded_at) for e in self._events))

    def _register(self, plan: PatientPlan) -> None:
        patient = {
            "encounter_id": plan.encounter_id, "ticket": plan.ticket,
            "registration_type": plan.registration_type, "appointment_at": stamp(plan.appointment_at),
            "status": "registered", "priority": plan.priority, "episode": 0,
            "arrived_at": None, "checked_in_at": None, "called_at": None,
            "service_started_at": None, "service_ended_at": None,
            "cancelled_at": None, "left_at": None, "queue_sequence": 0,
            "check_ins": [], "calls": [], "overdues": [],
        }
        if self._state["session"]["closed"]:
            patient["status"] = "session_closed"
        self._emit("REGISTERED", {"patient": patient}, plan.encounter_id)

    def _check_in(self, encounter_id: str, *, recheck: bool = False) -> None:
        patient = deepcopy(self._state["patients"][encounter_id])
        if patient["status"] in TERMINAL:
            return  # Late check-in never resurrects a cancelled/closed encounter.
        allowed = {"overdue"} if recheck else {"arrived"}
        if patient["status"] not in allowed:
            raise ValueError(f"Cannot check in a {patient['status']} patient")
        patient.update(status="waiting", episode=patient["episode"] + 1,
                       checked_in_at=stamp(self.now), queue_sequence=len(self._events) + 1)
        patient["check_ins"].append({"at": stamp(self.now), "episode": patient["episode"], "recheck": recheck})
        self._emit("RECHECKED_IN" if recheck else "CHECKED_IN", {"patient": patient}, encounter_id)

    def _handle(self, operation: str, payload: Any) -> None:
        if operation == "dispatch":
            self._dispatch_pending.discard(self.now)
            self._dispatch()
            return
        if operation == "finish":
            self._finish(*payload)
        elif operation == "register":
            self._register(self._plans[payload])
        elif operation == "arrive":
            patient = deepcopy(self._state["patients"][payload])
            if patient["status"] not in TERMINAL:
                patient.update(status="arrived", arrived_at=stamp(self.now))
                self._emit("ARRIVED", {"patient": patient}, payload)
        elif operation == "check_in":
            self._check_in(payload)
        elif operation == "open":
            session = deepcopy(self._state["session"])
            if not session["closed"]:
                session.update(opened=True, actual_start=stamp(self.now), known_delay_minutes=0.0)
                self._emit("SESSION_OPENED", {"session": session})
        elif operation == "action":
            self._action(payload)
        else:
            raise ValueError(f"Unknown operation {operation}")
        self._request_dispatch()

    def _sample_seconds(self, doctor_id: str) -> float:
        doctor, rng = self._doctors[doctor_id], self._rng[doctor_id]
        if doctor.std_minutes == 0:
            minutes = doctor.mean_minutes
        elif doctor.distribution == "gamma":
            minutes = rng.gammavariate((doctor.mean_minutes / doctor.std_minutes) ** 2,
                                      doctor.std_minutes ** 2 / doctor.mean_minutes)
        else:
            sigma_squared = math.log1p((doctor.std_minutes / doctor.mean_minutes) ** 2)
            minutes = rng.lognormvariate(math.log(doctor.mean_minutes) - sigma_squared / 2,
                                        math.sqrt(sigma_squared))
        return max(1.0, round(minutes * 60, 6))

    def _dispatch(self) -> None:
        if not self._state["session"]["opened"] or self._state["session"]["closed"]:
            return
        for room_id in sorted(self._state["rooms"]):
            while True:
                room = deepcopy(self._state["rooms"][room_id])
                queue = effective_queue(self._state)
                if room["paused"] or room["encounter_id"] is not None or not queue:
                    break
                patient = deepcopy(queue[0])
                encounter = patient["encounter_id"]
                patient.update(status="called", called_at=stamp(self.now))
                patient["calls"].append({"at": stamp(self.now), "episode": patient["episode"],
                                         "doctor_id": room["doctor_id"], "room_id": room_id})
                room["encounter_id"] = encounter
                self._emit("CALLED", {"patient": patient, "room": room}, encounter)
                if self._plans[encounter].miss_first_call and len(patient["calls"]) == 1:
                    patient["status"] = "overdue"
                    patient["overdues"].append({"at": stamp(self.now), "episode": patient["episode"]})
                    room["encounter_id"] = None
                    self._emit("OVERDUE", {"patient": patient, "room": room}, encounter)
                    delay = self._plans[encounter].recheck_delay_minutes
                    if delay is not None:
                        self._schedule(self.now + timedelta(minutes=delay), "action",
                                       Action(self.now + timedelta(minutes=delay), "recheck_in", encounter))
                    continue
                seconds = self._sample_seconds(room["doctor_id"])
                self._jobs[room_id] = {"remaining": seconds, "total": seconds, "generation": 0,
                                       "last_started": self.now, "doctor_id": room["doctor_id"]}
                patient.update(status="in_service", service_started_at=stamp(self.now))
                room.update(active_service_seconds=0.0, last_resumed_at=stamp(self.now))
                # Planned completion and sampled duration stay private until service finishes.
                self._emit("SERVICE_STARTED", {"patient": patient, "room": room}, encounter)
                self._schedule(self.now + timedelta(seconds=seconds), "finish", (room_id, 0), phase=1)
                break

    def _finish(self, room_id: str, generation: int) -> None:
        job = self._jobs.get(room_id)
        if job is None or generation != job["generation"] or self._state["rooms"][room_id]["paused"]:
            return  # A pause invalidates the previous completion timer.
        room = deepcopy(self._state["rooms"][room_id])
        patient = deepcopy(self._state["patients"][room["encounter_id"]])
        patient.update(status="completed", service_ended_at=stamp(self.now))
        room.update(encounter_id=None, active_service_seconds=0.0, last_resumed_at=None)
        completion = {"encounter_id": patient["encounter_id"], "doctor_id": job["doctor_id"],
                      "completed_at": stamp(self.now), "active_service_minutes": job["total"] / 60}
        self._emit("SERVICE_COMPLETED", {"patient": patient, "room": room, "completions": [completion]}, patient["encounter_id"])
        del self._jobs[room_id]

    def _pause(self, room_id: str, paused: bool) -> None:
        room = deepcopy(self._state["rooms"][room_id])
        if room["paused"] == paused:
            return
        job = self._jobs.get(room_id)
        if job is not None:
            if paused:
                spent = max(0.0, (self.now - job["last_started"]).total_seconds())
                job["remaining"] = max(0.0, job["remaining"] - spent)
                job["generation"] += 1
                room["active_service_seconds"] += spent
                room["last_resumed_at"] = None
            else:
                job["last_started"] = self.now
                room["last_resumed_at"] = stamp(self.now)
                self._schedule(self.now + timedelta(seconds=job["remaining"]), "finish",
                               (room_id, job["generation"]), phase=1)
        room["paused"] = paused
        self._emit("DOCTOR_PAUSED" if paused else "DOCTOR_RESUMED", {"room": room})

    def _action(self, action: Action) -> None:
        kind, payload, encounter = action.kind, action.payload, action.encounter_id
        if kind in {"pause", "resume"}:
            room_ids = [payload["room_id"]] if "room_id" in payload else sorted(self._state["rooms"])
            for room_id in room_ids:
                self._pause(room_id, kind == "pause")
        elif kind == "delay":
            value = float(payload["minutes"])
            if not math.isfinite(value) or value < 0:
                raise ValueError("Invalid known delay")
            session = deepcopy(self._state["session"])
            session["known_delay_minutes"] = value
            self._emit("DELAY_ANNOUNCED", {"session": session})
        elif kind == "recheck_in":
            self._check_in(encounter, recheck=True)
        elif kind == "mass_check_in":
            for patient_id in payload["encounter_ids"]:
                self._check_in(patient_id)
            self._emit("MASS_CHECK_IN_COMPLETED", {"encounter_ids": list(payload["encounter_ids"])})
        elif kind in {"cancel", "depart", "priority"}:
            patient = deepcopy(self._state["patients"][encounter])
            if patient["status"] in TERMINAL or patient["status"] in {"called", "in_service"}:
                raise ValueError(f"Cannot {kind} a {patient['status']} patient")
            if kind == "priority":
                if patient["status"] != "waiting":
                    raise ValueError("Priority requires check-in")
                patient["priority"] = max(1, int(payload.get("priority", 1)))
                event_type = "PRIORITY_INSERTED"
            else:
                patient["status"] = "cancelled" if kind == "cancel" else "left"
                patient["cancelled_at" if kind == "cancel" else "left_at"] = stamp(self.now)
                event_type = "CANCELLED" if kind == "cancel" else "DEPARTED"
            self._emit(event_type, {"patient": patient}, encounter)
        elif kind == "change_doctor":
            room = deepcopy(self._state["rooms"][payload["room_id"]])
            doctor_id = payload["doctor_id"]
            if doctor_id not in self._doctors or room["encounter_id"] is not None:
                raise ValueError("Doctor replacement requires a configured doctor and an idle room")
            if any(r["room_id"] != room["room_id"] and r["doctor_id"] == doctor_id for r in self._state["rooms"].values()):
                raise ValueError("Doctor already assigned to another room")
            room["doctor_id"] = doctor_id
            self._emit("DOCTOR_CHANGED", {"room": room})
        elif kind == "close":
            session = deepcopy(self._state["session"])
            session.update(closed=True, opened=False)
            self._emit("SESSION_CLOSED", {"session": session, "reason": payload.get("reason", "early_close")})
            for patient in list(self._state["patients"].values()):
                if patient["status"] not in TERMINAL | {"called", "in_service"}:
                    patient = deepcopy(patient)
                    patient["status"] = "session_closed"
                    self._emit("WAITING_ENDED", {"patient": patient}, patient["encounter_id"])
        else:
            raise ValueError(f"Unsupported action {kind}")
