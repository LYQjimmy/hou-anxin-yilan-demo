"""Interactive commands extending the original event engine/reducer, not a second simulator."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

from ..engine import Simulation
from ..replay import effective_queue
from ..schemas import Action, stamp


class InteractiveSimulation(Simulation):
    def __init__(self, scenario, seed):
        self.dispatch_mode = "manual"
        self.opening_at = scenario.session.actual_start
        super().__init__(scenario, seed)

    def _dispatch(self):
        if self.dispatch_mode == "automatic":
            super()._dispatch()

    def _handle(self, operation, payload):
        if operation == 'action' and payload.kind == 'recheck_in':
            # A staff member may have returned this patient before the preset timer.
            # Explicit API commands still validate and reject duplicate recheck-in.
            if self._state['patients'][payload.encounter_id]['status'] != 'overdue':
                return
        if operation == "finish":
            job = self._jobs.get(payload[0])
            if job and self.now < job["last_started"] + timedelta(seconds=job["remaining"]):
                return  # A manually completed prior patient may have left an old timer.
        if operation == "open" and self.now < self.opening_at:
            return
        # Manual early check-in must not be undone by the original planned arrivals.
        if operation == "arrive" and self._state["patients"][payload]["status"] != "registered":
            return
        if operation == "check_in" and self._state["patients"][payload]["status"] != "arrived":
            return
        super()._handle(operation, payload)

    def _patient(self, encounter):
        if encounter not in self._state["patients"]:
            raise ValueError("此就診不屬於目前場次")
        return deepcopy(self._state["patients"][encounter])

    def check_in(self, encounter):
        patient = self._patient(encounter)
        if patient["status"] not in {"registered", "arrived"} or self._state["session"]["closed"]:
            raise ValueError("只有尚未報到的有效就診可以報到")
        if patient["status"] == "registered":
            patient.update(status="arrived", arrived_at=stamp(self.now))
            self._emit("ARRIVED", {"patient": patient}, encounter)
        self._check_in(encounter)

    def call_next(self):
        session, room = self._state["session"], deepcopy(self._state["rooms"]["room-1"])
        if not session["opened"] or session["closed"] or room["paused"] or room["encounter_id"] is not None:
            raise ValueError("診間須已開診、未暫停且沒有正在叫號或看診的患者")
        queue = effective_queue(self._state)
        if not queue:
            raise ValueError("沒有已報到的有效候診患者")
        patient = deepcopy(queue[0])
        patient.update(status="called", called_at=stamp(self.now))
        patient["calls"].append({"at": stamp(self.now), "episode": patient["episode"], "doctor_id": room["doctor_id"], "room_id": room["room_id"]})
        room["encounter_id"] = patient["encounter_id"]
        self._emit("CALLED", {"patient": patient, "room": room}, patient["encounter_id"])

    def overdue(self, encounter):
        patient, room = self._patient(encounter), deepcopy(self._state["rooms"]["room-1"])
        if patient["status"] != "called" or room["encounter_id"] != encounter:
            raise ValueError("只有已叫號、尚未開始看診的患者可以登記過號")
        patient["status"] = "overdue"
        patient["overdues"].append({"at": stamp(self.now), "episode": patient["episode"]})
        room["encounter_id"] = None
        self._emit("OVERDUE", {"patient": patient, "room": room}, encounter)

    def start_service(self, encounter):
        patient, room = self._patient(encounter), deepcopy(self._state["rooms"]["room-1"])
        if patient["status"] != "called" or room["encounter_id"] != encounter or room["paused"]:
            raise ValueError("患者必須已叫號，且診間未暫停")
        seconds = self._sample_seconds(room["doctor_id"])
        self._jobs[room["room_id"]] = {"remaining": seconds, "total": seconds, "generation": 0,
                                     "last_started": self.now, "doctor_id": room["doctor_id"]}
        patient.update(status="in_service", service_started_at=stamp(self.now))
        room.update(active_service_seconds=0.0, last_resumed_at=stamp(self.now))
        self._emit("SERVICE_STARTED", {"patient": patient, "room": room}, encounter)
        self._schedule(self.now + timedelta(seconds=seconds), "finish", (room["room_id"], 0), phase=1)

    def finish_service(self, encounter):
        patient, room = self._patient(encounter), self._state["rooms"]["room-1"]
        if patient["status"] != "in_service" or room["encounter_id"] != encounter or room["paused"]:
            raise ValueError("只能結束未暫停且正在進行的看診")
        job = self._jobs["room-1"]
        elapsed = room["active_service_seconds"] + max(0, (self.now - job["last_started"]).total_seconds())
        if elapsed < 1:
            raise ValueError("請先啟動或推進模擬時鐘至少 1 秒，再結束看診")
        # Manual completion records elapsed service, never a not-yet-observed planned duration.
        job["total"] = elapsed
        job["generation"] += 1
        self._finish("room-1", job["generation"])

    def execute(self, kind, payload):
        encounter = payload.get("encounter_id")
        if kind == "mode":
            if payload["dispatch_mode"] not in {"manual", "automatic"}:
                raise ValueError("Invalid dispatch mode")
            self.dispatch_mode = payload["dispatch_mode"]
            self._emit("DISPATCH_MODE_CHANGED", {"dispatch_mode": self.dispatch_mode})
        elif kind == "check_in":
            self.check_in(encounter)
        elif kind == "call_next":
            self.call_next()
        elif kind == "overdue":
            self.overdue(encounter)
        elif kind == "start_service":
            self.start_service(encounter)
        elif kind == "finish_service":
            self.finish_service(encounter)
        elif kind == "delay_open":
            if self._state["session"]["opened"] or self._state["session"]["closed"]:
                raise ValueError("延遲開診只能用於尚未開診的場次；已開診請使用暫停")
            self.opening_at = max(self.opening_at, self.now) + timedelta(minutes=payload["minutes"])
            self._action(Action(self.now, "delay", payload={"minutes": (self.opening_at - self.now).total_seconds() / 60}))
            self._schedule(self.opening_at, "open")
        elif kind == "transmission_delay":
            self.scenario = replace(self.scenario, session=replace(self.scenario.session,
                                    transmission_delay_seconds=payload["seconds"], event_delays=()))
            self._emit("TRANSMISSION_DELAY_CHANGED", {"seconds": payload["seconds"]})
        elif kind == "mass_check_in":
            for patient_id in payload["encounter_ids"]:
                self.check_in(patient_id)
            self._emit("MASS_CHECK_IN_COMPLETED", {"encounter_ids": payload["encounter_ids"]})
        elif kind in {"pause", "resume", "priority", "recheck_in", "cancel", "close", "change_doctor"}:
            if encounter is not None:
                self._patient(encounter)
            if kind == "recheck_in" and self._patient(encounter)["status"] != "overdue":
                raise ValueError("只有過號患者可以重新報到")
            details = {"room_id": "room-1", "doctor_id": payload["doctor_id"]} if kind == "change_doctor" else {}
            self._action(Action(self.now, kind, encounter, details))
        else:
            raise ValueError("Unsupported interactive command")
        self._request_dispatch()
        self.advance_to(self.now)

    def next_step_time(self):
        if not self._heap:
            return self.now + timedelta(seconds=60)
        return max(self.now + timedelta(microseconds=1), self._heap[0][0])
