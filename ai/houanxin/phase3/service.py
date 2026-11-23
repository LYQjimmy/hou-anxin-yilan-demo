"""Transactional coordinator shared by patients, hospital and simulation controls."""

from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import threading
import time
from uuid import uuid4, uuid5, NAMESPACE_URL

from ..replay import effective_queue, replay
from ..schemas import canonical, parse_time, stamp
from .config import DomainError, utc_now
from .engine import InteractiveSimulation
from .prediction import Predictor
from .scenarios import CATALOG, demo_scenario, deserialize_scenario, public_catalog
from .security import Authorization
from .storage import Store

EVENT_LABELS = {"CALLED": "已更新叫號", "OVERDUE": "患者已登記過號", "RECHECKED_IN": "過號患者已重新報到",
                "PRIORITY_INSERTED": "優先就診順序已更新", "DOCTOR_PAUSED": "醫師暫停看診", "DOCTOR_RESUMED": "醫師已恢復看診",
                "DELAY_ANNOUNCED": "門診延後開診", "SESSION_OPENED": "門診已開始", "SESSION_CLOSED": "本場門診已結束",
                "DOCTOR_CHANGED": "本場看診醫師已更換", "MASS_CHECK_IN_COMPLETED": "一批患者完成報到",
                "TRANSMISSION_DELAY_CHANGED": "資料傳輸狀態已調整", "SERVICE_COMPLETED": "患者已完成看診"}


class Coordinator:
    def __init__(self, settings, predictor=None):
        self.settings = settings
        self.lock = threading.RLock()
        if settings.database_url:
            from .postgres import PostgresStore
            self.store = PostgresStore(settings.data_dir, settings.database_url, settings.database_schema)
        else:
            self.store = Store(settings.data_dir)
        self.auth = Authorization(self.store, settings.credentials)
        self.predictor = predictor or Predictor(settings.model_dir, settings.model_names, settings.model_threads)
        self.engines, self.anchors = {}, {}
        self.running_ids = set()
        self.stop_event = threading.Event()
        self.thread = None
        with self.lock, self.store.transaction() as db:
            for name, status in self.predictor.status.items():
                db.execute("INSERT INTO model_versions VALUES(?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET version=excluded.version,status=excluded.status,artifact_sha256=excluded.artifact_sha256,loaded_at=excluded.loaded_at",
                           (name, status["version"], status["status"], status["sha256"], utc_now()))
        for slot in self.store.db.execute("SELECT * FROM sessions").fetchall():
            engine = self._restore(slot)
            self.engines[slot["session_id"]] = engine
            self.anchors[slot["session_id"]] = time.monotonic()
            if self._run(slot)["control_status"] == "running":
                self.running_ids.add(slot["session_id"])
        if settings.seed_defaults and not self.engines:
            for i, clinic in enumerate(CATALOG):
                self.create_session(clinic["id"], ["A", "B", "C"][i % 3], 42, "local-simulation",
                                    str(uuid5(NAMESPACE_URL, "houanxin-phase3-demo:" + clinic["id"])), slot_id="demo-" + clinic["id"])
        if settings.background_clock:
            self.thread = threading.Thread(target=self._clock_loop, name="houanxin-simulation-clock", daemon=True)
            self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=10)
        with self.lock:
            self.store.close()

    def _slot(self, session_id):
        row = self.store.db.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if row is None:
            raise DomainError("SESSION_NOT_FOUND", "找不到這個模擬門診場次", 404)
        return row

    def _run(self, slot):
        return self.store.db.execute("SELECT * FROM runs WHERE run_id=?", (slot["current_run_id"],)).fetchone()

    def _restore(self, slot):
        run = self._run(slot)
        engine = InteractiveSimulation(deserialize_scenario(json.loads(run["scenario_json"])), slot["seed"])
        engine.advance_to(parse_time(run["initial_clock"]))
        for operation in self.store.db.execute("SELECT * FROM operations WHERE run_id=? ORDER BY operation_sequence", (run["run_id"],)):
            engine.advance_to(parse_time(operation["simulation_time"]))
            engine.execute(operation["kind"], json.loads(operation["payload_json"]))
        engine.advance_to(parse_time(run["simulation_time"]))
        saved = [row[0] for row in self.store.db.execute("SELECT event_json FROM events WHERE run_id=? ORDER BY event_sequence", (run["run_id"],))]
        if saved != [canonical(event) for event in engine.events] or canonical(engine.state) != run["actual_state_json"]:
            raise RuntimeError("Persisted simulation replay mismatch; refusing to invent a new state")
        return engine

    def _knowledge(self, engine):
        events = engine.events
        state = replay(events, as_of=engine.now, knowledge=True)
        pending = state["last_sequence"] < len(events)
        lag = max(0, (engine.now - parse_time(events[state["last_sequence"]].occurred_at)).total_seconds()) if pending else 0
        return state, events, pending, lag

    def _persist(self, db, session_id, engine, version, control_status, speed):
        state, events, pending, _ = self._knowledge(engine)
        actual = engine.state
        previous_sequence = db.execute("SELECT COALESCE(MAX(event_sequence),0) FROM events WHERE run_id=?", (engine.run_id,)).fetchone()[0]
        for event in events[previous_sequence:]:
            db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?)", (event.event_id, event.run_id, event.event_sequence,
                       event.event_type, event.encounter_id, event.occurred_at, event.recorded_at, canonical(event)))
        for patient in actual["patients"].values():
            db.execute("INSERT INTO patients VALUES(?,?,?,?,?) ON CONFLICT(run_id,encounter_id) DO UPDATE SET status=excluded.status,state_json=excluded.state_json",
                       (engine.run_id, patient["encounter_id"], patient["ticket"], patient["status"], canonical(patient)))
        predictions = self.predictor.compute(state, engine.now, version, stale=pending)
        if self.settings.environment == "staging" and db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] + len(predictions) > self.settings.max_predictions:
            raise DomainError("STORAGE_LIMIT", "展示紀錄已達上限，請由擁有者匯出備份後另建獨立測試資料庫", 409)
        for encounter, prediction in predictions.items():
            patient = state["patients"][encounter]
            prior = db.execute("SELECT primary_json,state_version,generated_at FROM predictions WHERE run_id=? AND encounter_id=? AND episode=? ORDER BY state_version DESC LIMIT 1", (engine.run_id, encounter, patient["episode"])).fetchone()
            primary = prediction["primary"]
            if prior:
                previous = json.loads(prior[0])
                if primary["minutes"] is not None and previous["minutes"] is not None and primary["model_version"] == previous["model_version"]:
                    primary["previous_minutes"] = previous["minutes"]
                    primary["delta_minutes"] = primary["minutes"] - previous["minutes"]
                    primary["previous_state_version"] = prior["state_version"]
                    primary["previous_generated_at"] = prior["generated_at"]
            identifier = str(uuid5(NAMESPACE_URL, f"houanxin-prediction:{engine.run_id}:{encounter}:{version}"))
            db.execute("INSERT INTO predictions(prediction_id,run_id,encounter_id,episode,prediction_at,generated_at,state_version,known_event_sequence,features_json,models_json,primary_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (identifier, engine.run_id, encounter, patient["episode"], stamp(engine.now), primary["generated_at"], version,
                        state["last_sequence"], canonical(prediction["features"]), canonical(prediction["models"]), canonical(primary)))
        self._label_outcomes(db, engine.run_id, events[:state["last_sequence"]])
        db.execute("UPDATE runs SET simulation_time=?,control_status=?,speed=?,dispatch_mode=?,actual_state_json=?,observed_state_json=?,known_event_sequence=?,updated_at=? WHERE run_id=?",
                   (stamp(engine.now), control_status, speed, engine.dispatch_mode, canonical(actual), canonical(state), state["last_sequence"], utc_now(), engine.run_id))
        db.execute("UPDATE sessions SET state_version=?,current_run_id=? WHERE session_id=?", (version, engine.run_id, session_id))

    def _label_outcomes(self, db, run_id, received):
        calls, terminals = {}, {}
        for event in received:
            if event.event_type == "CALLED":
                calls.setdefault((event.encounter_id, event.event_payload["patient"]["episode"]), event)
            elif event.event_type in {"CANCELLED", "DEPARTED", "WAITING_ENDED"}:
                terminals[event.encounter_id] = event
        for row in db.execute("SELECT * FROM predictions WHERE run_id=? AND outcome_status='pending'", (run_id,)).fetchall():
            call = calls.get((row["encounter_id"], row["episode"]))
            if call:
                wait = (parse_time(call.occurred_at) - parse_time(row["prediction_at"])).total_seconds() / 60
                if wait < 0:
                    db.execute("UPDATE predictions SET outcome_status='already_called_before_snapshot' WHERE prediction_id=?", (row["prediction_id"],))
                else:
                    db.execute("UPDATE predictions SET outcome_status='observed',next_called_at=?,actual_wait_minutes=? WHERE prediction_id=?", (call.occurred_at, wait, row["prediction_id"]))
            elif row["encounter_id"] in terminals:
                terminal = terminals[row["encounter_id"]]
                if parse_time(terminal.occurred_at) >= parse_time(row["prediction_at"]):
                    db.execute("UPDATE predictions SET outcome_status=? WHERE prediction_id=?", (terminal.event_type.lower(), row["prediction_id"]))

    def _insert_run(self, db, session_id, scenario, seed, generation, version):
        engine = InteractiveSimulation(scenario, seed)
        engine.advance_to(scenario.session.scheduled_start)
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
                   (engine.run_id, session_id, generation, canonical(scenario), stamp(engine.now), stamp(engine.now),
                    "paused", 1, "manual", "{}", "{}", 0, utc_now()))
        self._persist(db, session_id, engine, version, "paused", 1)
        return engine

    def create_session(self, clinic_id, scenario_name, seed, owner, command_id, *, slot_id=None):
        key = "create:" + owner
        command_digest = hashlib.sha256(canonical([clinic_id, scenario_name, seed]).encode()).hexdigest()
        with self.lock:
            cached = self._cached(key, command_id, owner, command_digest)
            if cached:
                return cached
            if len(self.engines) >= self.settings.max_sessions:
                raise DomainError("SESSION_LIMIT", "已達此展示環境的場次上限", 409)
            session_id = slot_id or "session-" + uuid4().hex[:16]
            try:
                scenario = demo_scenario(clinic_id, scenario_name, session_id, 1)
            except ValueError as error:
                raise DomainError("INVALID_SCENARIO", str(error), 422) from None
            with self.store.transaction() as db:
                db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?)", (session_id, clinic_id, scenario_name, seed, owner, 1, scenario.run_id(seed), 1, utc_now()))
                engine = self._insert_run(db, session_id, scenario, seed, 1, 1)
                result = {"session_id": session_id, "run_id": engine.run_id, "state_version": 1, "data_origin": "synthetic"}
                db.execute("INSERT INTO commands VALUES(?,?,?,?,?,?)", (key, command_id, owner, command_digest, canonical(result), utc_now()))
            self.engines[session_id] = engine
            self.anchors[session_id] = time.monotonic()
            return result

    def _cached(self, session_id, command_id, actor, digest):
        row = self.store.db.execute("SELECT * FROM commands WHERE session_id=? AND command_id=?", (session_id, command_id)).fetchone()
        if row:
            if row["actor"] != actor or row["digest"] != digest:
                raise DomainError("IDEMPOTENCY_CONFLICT", "相同指令識別碼不能用於不同內容或操作者")
            return json.loads(row["response_json"])
        return None

    def mutate(self, session_id, principal, category, body):
        payload = body.model_dump(mode="json", exclude_none=True)
        digest = hashlib.sha256(canonical([category, payload]).encode()).hexdigest()
        with self.lock:
            slot = self._slot(session_id)
            if category != "hospital" and (principal.role != "simulation" or slot["owner"] != principal.actor):
                raise DomainError("FORBIDDEN", "只能控制自己擁有的模擬場次", 403)
            cached = self._cached(session_id, str(body.command_id), principal.actor, digest)
            if cached:
                return cached
            if str(body.expected_run_id) != slot["current_run_id"] or body.expected_version != slot["state_version"]:
                raise DomainError("STALE_REVISION", "場次或狀態已更新，請重新確認後再操作")
            engine = deepcopy(self.engines[session_id])
            run = self._run(slot)
            control, speed, operations = run["control_status"], run["speed"], []
            operation = payload.get("operation", payload.get("kind"))
            def perform(kind, values):
                operations.append((stamp(engine.now), kind, values))
                engine.execute(kind, values)
            try:
                if category == "hospital":
                    if engine.dispatch_mode != "manual":
                        perform("mode", {"dispatch_mode": "manual"})
                    perform(operation, {k: payload[k] for k in ("encounter_id",) if k in payload})
                elif category == "events":
                    perform(operation, {k: payload[k] for k in ("encounter_id", "encounter_ids", "doctor_id", "minutes", "seconds") if k in payload})
                elif operation in {"start", "resume"}:
                    running = self.store.db.execute("SELECT COUNT(*) FROM runs WHERE control_status='running' AND archived=0").fetchone()[0]
                    if control != "running" and running >= self.settings.max_running:
                        raise DomainError("RUNNING_LIMIT", "請先暫停其他場次，再啟動此模擬", 409)
                    mode = payload.get("dispatch_mode", engine.dispatch_mode)
                    if mode != engine.dispatch_mode:
                        perform("mode", {"dispatch_mode": mode})
                    control = "running"
                elif operation == "pause":
                    control = "paused"
                elif operation == "speed":
                    speed = payload["speed"]
                elif operation == "mode":
                    perform("mode", {"dispatch_mode": payload["dispatch_mode"]})
                elif operation == "step":
                    if control == "running":
                        raise ValueError("請先暫停模擬時鐘，再執行單步推進")
                    until = engine.now + timedelta(seconds=payload["seconds"]) if "seconds" in payload else engine.next_step_time()
                    engine.advance_to(until)
                elif operation != "reset":
                    raise ValueError("未知控制操作")
            except (ValueError, KeyError) as error:
                raise DomainError("INVALID_TRANSITION", str(error)) from None
            version = slot["state_version"] + 1
            with self.store.transaction() as db:
                if category == "control" and operation == "reset":
                    generation = slot["generation"] + 1
                    scenario = demo_scenario(slot["clinic_id"], slot["scenario"], session_id, generation)
                    db.execute("UPDATE runs SET archived=1,control_status='paused' WHERE run_id=?", (slot["current_run_id"],))
                    db.execute("UPDATE sessions SET generation=? WHERE session_id=?", (generation, session_id))
                    engine = self._insert_run(db, session_id, scenario, slot["seed"], generation, version)
                else:
                    sequence = db.execute("SELECT COALESCE(MAX(operation_sequence),0) FROM operations WHERE run_id=?", (engine.run_id,)).fetchone()[0]
                    for i, (at, kind, values) in enumerate(operations, 1):
                        db.execute("INSERT INTO operations VALUES(?,?,?,?,?)", (engine.run_id, sequence + i, at, kind, canonical(values)))
                    self._persist(db, session_id, engine, version, control, speed)
                result = {"session_id": session_id, "run_id": engine.run_id, "state_version": version, "data_origin": "synthetic"}
                db.execute("INSERT INTO commands VALUES(?,?,?,?,?,?)", (session_id, str(body.command_id), principal.actor, digest, canonical(result), utc_now()))
            self.engines[session_id] = engine
            self.anchors[session_id] = time.monotonic()
            if control == "running" and operation != "reset":
                self.running_ids.add(session_id)
            else:
                self.running_ids.discard(session_id)
            return result

    def tick(self, elapsed_by_session):
        with self.lock:
            for session_id, elapsed in elapsed_by_session.items():
                slot = self._slot(session_id)
                run = self._run(slot)
                if run["control_status"] != "running" or elapsed <= 0:
                    continue
                engine = deepcopy(self.engines[session_id])
                engine.advance_to(engine.now + timedelta(seconds=min(elapsed, 5.0) * run["speed"]))
                control = "paused" if engine.state["session"]["closed"] else "running"
                try:
                    with self.store.transaction() as db:
                        self._persist(db, session_id, engine, slot["state_version"] + 1, control, run["speed"])
                except DomainError as error:
                    if error.code != "STORAGE_LIMIT":
                        raise
                    # Preserve every committed record; never silently purge data.
                    with self.store.transaction() as db:
                        db.execute("UPDATE runs SET control_status='paused' WHERE run_id=?", (run["run_id"],))
                    self.running_ids.discard(session_id)
                    continue
                if control == "paused":
                    self.running_ids.discard(session_id)
                self.engines[session_id] = engine

    def _clock_loop(self):
        while not self.stop_event.wait(self.settings.tick_seconds):
            with self.lock:
                now = time.monotonic()
                elapsed = {key: now - self.anchors[key] for key in self.running_ids}
                try:
                    self.tick(elapsed)
                except DomainError as error:
                    if error.code == "WRITER_REPLACED":
                        self.stop_event.set()
                    else:
                        logging.getLogger(__name__).warning("Simulation paused: %s", error.code)
                except Exception:
                    logging.getLogger(__name__).exception("Simulation tick failed; uncommitted state discarded")
                self.anchors.update({key: now for key in self.anchors})

    def view(self, session_id):
        with self.lock, self.store.read_scope():
            slot = self._slot(session_id)
            run, engine = self._run(slot), self.engines[session_id]
            state = json.loads(run["observed_state_json"])
            events = engine.events
            sequence = state["last_sequence"]
            pending = sequence < len(events)
            lag = max(0, (engine.now - parse_time(events[sequence].occurred_at)).total_seconds()) if pending else 0
            clock_old = run["control_status"] == "running" and (datetime.now(timezone.utc) - parse_time(run["updated_at"])).total_seconds() > self.settings.stale_seconds
            stale = pending or clock_old
            current = {r["encounter_id"]: r for r in self.store.db.execute("SELECT * FROM predictions WHERE run_id=? AND state_version=?", (engine.run_id, slot["state_version"]))}
            queue = effective_queue(state)
            ahead = {p["encounter_id"]: i for i, p in enumerate(queue)}
            patients = []
            for patient in sorted(state["patients"].values(), key=lambda p: p["ticket"]):
                record = current.get(patient["encounter_id"])
                prediction = json.loads(record["primary_json"]) if record and patient["status"] == "waiting" else {
                    "status": "not_waiting", "minutes": None, "source": "unavailable", "state_version": slot["state_version"],
                    "known_event_sequence": sequence, "reason": "此就診目前不在有效候診隊列", "data_origin": "synthetic"}
                if stale:
                    prediction.update(status="stale", minutes=None, previous_minutes=None, delta_minutes=None,
                                      previous_state_version=None, previous_generated_at=None,
                                      reason="資料尚未同步或已過期，暫不顯示等待預估")
                patients.append({"encounter_id": patient["encounter_id"], "ticket": patient["ticket"], "status": patient["status"],
                                 "episode": patient["episode"], "priority": patient["priority"], "effective_ahead": ahead.get(patient["encounter_id"]),
                                 "called_at": patient["called_at"], "checked_in_at": patient["checked_in_at"],
                                 "service_started_at": patient["service_started_at"], "prediction": prediction})
            by_id = {p["encounter_id"]: p for p in patients}
            calls = [e for e in events[:sequence] if e.event_type == "CALLED"]
            active = next((p for p in patients if p["status"] in {"called", "in_service"}), None)
            notices = [{"event_id": e.event_id, "event_sequence": e.event_sequence, "event_type": e.event_type,
                        "occurred_at": e.occurred_at, "message": EVENT_LABELS[e.event_type]} for e in events[:sequence]
                       if e.event_type in EVENT_LABELS][-10:][::-1]
            now = datetime.now(timezone.utc)
            clinic = next(c for c in CATALOG if c['id'] == slot['clinic_id'])
            initial_doctor = f"synthetic-doctor-{clinic['doctor_number']:02d}"
            active_doctors = sorted({r['doctor_id'] for r in state['rooms'].values()})
            return {"session_id": session_id, "run_id": engine.run_id, "generation": slot["generation"], "clinic_id": slot["clinic_id"],
                    "scenario": slot["scenario"], "state_version": slot["state_version"], "known_event_sequence": sequence,
                    "simulation_time": stamp(engine.now), "generated_at": now.isoformat(),
                    "expires_at": (now + timedelta(seconds=self.settings.stale_seconds)).isoformat(),
                    "control_status": run["control_status"], "dispatch_mode": engine.dispatch_mode, "speed": run["speed"],
                    "opened": state["session"]["opened"], "closed": state["session"]["closed"],
                    "paused": any(r["paused"] for r in state["rooms"].values()),
                    "current_ticket": calls[-1].event_payload["patient"]["ticket"] if calls else None,
                    "active_ticket": active["ticket"] if active else None, "waiting_count": len(queue),
                    "checked_in_count": sum(p["checked_in_at"] is not None for p in patients),
                    "overdue_count": sum(p["status"] == "overdue" for p in patients), "room_ids": sorted(state["rooms"]),
                    "stream_lag_seconds": lag, "stale": stale, "doctor_ids": active_doctors,
                    "doctor_display": clinic['doctor'] if active_doctors == [initial_doctor] else '支援醫師',
                    "available_doctors": sorted(state["doctors"]), "patients": patients,
                    "queue": [by_id[p["encounter_id"]] for p in queue], "notices": notices, "data_origin": "synthetic"}

    def sessions(self, clinic_id=None):
        with self.lock, self.store.read_scope():
            query = "SELECT session_id FROM sessions" + (" WHERE clinic_id=?" if clinic_id is not None else "") + " ORDER BY created_at,session_id"
            ids = [r[0] for r in self.store.db.execute(query, (clinic_id,) if clinic_id is not None else ())]
            return [self.view(identifier) for identifier in ids]

    def catalog(self):
        with self.lock:
            sessions = self.sessions()
            return [{**clinic, "sessions": [v for v in sessions if v["clinic_id"] == clinic["id"]]} for clinic in public_catalog()]

    def event_log(self, session_id, limit=100):
        with self.lock:
            slot = self._slot(session_id)
            engine = self.engines[session_id]
            sequence = self._run(slot)["known_event_sequence"]
            return [{**event.to_dict(), "received": event.event_sequence <= sequence} for event in engine.events[-limit:]][::-1]

    def analysis(self, session_id):
        with self.lock:
            slot = self._slot(session_id)
            rows = self.store.db.execute("SELECT * FROM predictions WHERE run_id=? ORDER BY state_version,prediction_id", (slot["current_run_id"],)).fetchall()
            complete = [r for r in rows if r["outcome_status"] == "observed"]
            matched = [r for r in complete if {"lightgbm", "rules"} <= set(json.loads(r["models_json"]))]
            stats = {}
            for model in ("lightgbm", "random_forest", "rules"):
                eligible = [r for r in matched if model in json.loads(r["models_json"])]
                count = Counter(r["encounter_id"] for r in eligible)
                if not eligible:
                    stats[model] = {"mae": None, "hit_3": None, "snapshots": 0, "encounters": 0}
                    continue
                total = sum(1 / count[r["encounter_id"]] for r in eligible)
                errors = [(abs(json.loads(r["models_json"])[model]["minutes"] - r["actual_wait_minutes"]), 1 / count[r["encounter_id"]]) for r in eligible]
                stats[model] = {"mae": sum(e * w for e, w in errors) / total,
                                "hit_3": sum(w for e, w in errors if e <= 3) / total,
                                "snapshots": len(eligible), "encounters": len(count)}
            tickets = {r["encounter_id"]: r["ticket"] for r in self.store.db.execute("SELECT * FROM patients WHERE run_id=?", (slot["current_run_id"],))}
            history = []
            for row in rows[-30:][::-1]:
                models = json.loads(row["models_json"])
                history.append({"prediction_id": row["prediction_id"], "ticket": tickets[row["encounter_id"]],
                                "prediction_at": row["prediction_at"], "state_version": row["state_version"],
                                "outcome_status": row["outcome_status"], "actual_wait_minutes": row["actual_wait_minutes"],
                                "models": {name: {**value, "absolute_error": abs(value["minutes"] - row["actual_wait_minutes"]) if row["outcome_status"] == "observed" else None} for name, value in models.items()}})
            return {"session_id": session_id, "run_id": slot["current_run_id"], "state_version": slot["state_version"],
                    "source": "current_interactive_run", "weighting": "equal_encounter", "data_origin": "synthetic",
                    "total_snapshots": len(rows), "observed_snapshots": len(complete), "matched_snapshots": len(matched),
                    "metrics": stats, "history": history, "model_status": self.predictor.status}

    def replay_check(self, session_id, principal):
        with self.lock:
            slot = self._slot(session_id)
            if slot["owner"] != principal.actor:
                raise DomainError("FORBIDDEN", "只能重播自己的場次", 403)
            engine = self._restore(slot)
            return {"consistent": engine.state == self.engines[session_id].state,
                    "events": len(engine.events), "event_sha256": hashlib.sha256(canonical(engine.events).encode()).hexdigest(),
                    "simulation_time": stamp(engine.now), "data_origin": "synthetic"}

    def export(self, session_id, principal):
        with self.lock:
            slot = self._slot(session_id)
            if slot["owner"] != principal.actor:
                raise DomainError("FORBIDDEN", "只能匯出自己的場次", 403)
            run = self._run(slot)
            return {"schema_version": "phase3-1", "data_origin": "synthetic", "session": dict(slot),
                    "run": dict(run), "events": [e.to_dict() for e in self.engines[session_id].events],
                    "operations": [dict(r) for r in self.store.db.execute("SELECT * FROM operations WHERE run_id=? ORDER BY operation_sequence", (run["run_id"],))],
                    "predictions": [dict(r) for r in self.store.db.execute("SELECT * FROM predictions WHERE run_id=? ORDER BY state_version", (run["run_id"],))],
                    "analysis": self.analysis(session_id), "model_versions": self.predictor.status,
                    "note": "私有合成實驗；scenario_json 為重現設定，不是模型輸入；沒有未來抽樣服務長度或模型權重。"}
