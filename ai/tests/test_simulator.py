from dataclasses import replace
from datetime import datetime, timedelta
import ast
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from houanxin.engine import Simulation
from houanxin.export import export_run
from houanxin.features import FEATURE_NAMES, generate_rows, snapshot, training_row
from houanxin.replay import effective_queue, replay, validate_state
from houanxin.scenarios import preset
from houanxin.schemas import Action, DoctorConfig, Event, PatientPlan, Scenario, SessionConfig, canonical, parse_time, stamp

START = datetime.fromisoformat("2026-11-06T09:00:00+08:00")


def at(minutes):
    return START + timedelta(minutes=minutes)


def simple(*, count=3, mean=10, std=0, actions=(), delayed=(), rooms=1, actual_start=None):
    doctors = (DoctorConfig("d1", mean, std), DoctorConfig("d2", 4, 0))
    session = SessionConfig("synthetic-clinic", "家醫科", "synthetic-session", "morning", START,
                            actual_start or START, doctors, tuple(d.doctor_id for d in doctors[:rooms]),
                            event_delays=tuple(delayed))
    patients = tuple(PatientPlan(f"p{i}", i + 1, at(i * 10), at(-1), at(-1)) for i in range(count))
    return Scenario("synthetic-test", session, patients, tuple(actions))


class SimulatorTests(unittest.TestCase):
    def test_same_config_seed_is_byte_reproducible(self):
        for name in "ABC":
            for seed in (0, 42, 137):
                with self.subTest(scenario=name, seed=seed):
                    first, second = Simulation(preset(name), seed), Simulation(preset(name), seed)
                    first.run()
                    second.run()
                    self.assertEqual(canonical(first.events), canonical(second.events))
                    self.assertEqual(first.state, second.state)

    def test_different_seed_changes_service_truth(self):
        simulations = [Simulation(preset("A"), seed) for seed in (1, 2)]
        for simulation in simulations:
            simulation.run()
        self.assertNotEqual(simulations[0].state["completions"], simulations[1].state["completions"])

    def test_stepwise_and_full_run_match(self):
        first, second = Simulation(preset("B"), 42), Simulation(preset("B"), 42)
        first.run()
        for minutes in range(-4, 121):
            second.advance_to(at(minutes))
        second.run()
        self.assertEqual(first.events, second.events)
        self.assertEqual(first.state, second.state)

    def test_timezone_validation_and_clock_never_backwards(self):
        with self.assertRaises(ValueError):
            replace(simple().session, scheduled_start=datetime(2026, 11, 6))
        simulation = Simulation(simple(), 1)
        with self.assertRaises(ValueError):
            simulation.advance_to(at(-100))
        with self.assertRaises(ValueError):
            simulation.schedule_action(Action(at(-100), "pause"))

    def test_invalid_configuration_rejected(self):
        for changes in ({"mean_minutes": 0}, {"std_minutes": -1}, {"mean_minutes": float("nan")}):
            with self.assertRaises(ValueError):
                DoctorConfig("bad", **changes)
        with self.assertRaises(ValueError):
            replace(simple().session, room_doctor_ids=("d1", "d1"))
        with self.assertRaises(ValueError):
            replace(simple().session, transmission_delay_seconds=-1)
        with self.assertRaises(ValueError):
            replace(simple(), patients=(simple().patients[0], simple().patients[0]))

    def test_event_ids_sequence_and_causal_times(self):
        simulation = Simulation(preset("C"), 42)
        simulation.run()
        events = simulation.events
        self.assertEqual([e.event_sequence for e in events], list(range(1, len(events) + 1)))
        self.assertEqual(len({e.event_id for e in events}), len(events))
        occurred = [parse_time(e.occurred_at) for e in events]
        self.assertEqual(occurred, sorted(occurred))
        self.assertTrue(all(parse_time(e.recorded_at) >= parse_time(e.occurred_at) for e in events))
        self.assertTrue(all(e.data_origin == "synthetic" for e in events))
        self.assertTrue(any(e.recorded_at > e.occurred_at for e in events))

    def test_every_prefix_has_valid_non_conflicting_state(self):
        simulation = Simulation(preset("C"), 42)
        simulation.run()
        for end in range(1, len(simulation.events) + 1):
            validate_state(replay(simulation.events[:end]))
        for patient in simulation.state["patients"].values():
            if patient["service_ended_at"]:
                self.assertLessEqual(parse_time(patient["arrived_at"]), parse_time(patient["checked_in_at"]))
                self.assertLessEqual(parse_time(patient["checked_in_at"]), parse_time(patient["called_at"]))
                self.assertLessEqual(parse_time(patient["called_at"]), parse_time(patient["service_started_at"]))
                self.assertLess(parse_time(patient["service_started_at"]), parse_time(patient["service_ended_at"]))

    def test_overdue_requires_explicit_recheck_and_new_episode(self):
        scenario = simple(count=2)
        missed = replace(scenario.patients[0], miss_first_call=True)
        scenario = replace(scenario, patients=(missed, scenario.patients[1]), actions=(Action(at(3), "recheck_in", "p0"),))
        simulation = Simulation(scenario, 1)
        simulation.advance_to(at(1))
        self.assertEqual(simulation.state["patients"]["p0"]["status"], "overdue")
        self.assertFalse(any(p["encounter_id"] == "p0" for p in effective_queue(simulation.state)))
        simulation.run()
        patient = simulation.state["patients"]["p0"]
        self.assertEqual([c["episode"] for c in patient["calls"]], [1, 2])
        self.assertEqual(len(patient["overdues"]), 1)
        self.assertEqual(patient["status"], "completed")
        self.assertEqual(patient["calls"][1]["at"], stamp(at(10)))

    def test_priority_changes_order_not_ticket_status(self):
        simulation = Simulation(simple(actions=(Action(at(1), "priority", "p2"),)), 1)
        simulation.run()
        self.assertEqual([e.encounter_id for e in simulation.events if e.event_type == "CALLED"], ["p0", "p2", "p1"])

    def test_cancellation_does_not_complete_or_call(self):
        simulation = Simulation(simple(actions=(Action(at(1), "cancel", "p2"),)), 1)
        simulation.run()
        patient = simulation.state["patients"]["p2"]
        self.assertEqual(patient["status"], "cancelled")
        self.assertIsNone(patient["service_ended_at"])
        self.assertEqual(patient["calls"], [])
        row = training_row(simulation.events, "p2", at(0), simulation.now)
        self.assertEqual(row["target"]["outcome_status"], "cancelled")
        self.assertFalse(row["target"]["outcome_observed"])
        self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_departure_is_censored_not_zero(self):
        simulation = Simulation(simple(actions=(Action(at(1), "depart", "p2"),)), 1)
        simulation.run()
        row = training_row(simulation.events, "p2", at(0), simulation.now)
        self.assertEqual(row["target"]["outcome_status"], "left")
        self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_pause_suspends_active_service_without_resampling(self):
        simulation = Simulation(simple(count=2, actions=(Action(at(2), "pause"), Action(at(7), "resume"))), 1)
        simulation.advance_to(at(6))
        self.assertEqual(simulation.state["patients"]["p0"]["status"], "in_service")
        features = snapshot(simulation.events, "p1", at(6))["features"]
        self.assertEqual(features["current_service_elapsed_minutes"], 2)
        self.assertTrue(features["known_paused"])
        simulation.run()
        self.assertEqual(simulation.state["patients"]["p0"]["service_ended_at"], stamp(at(15)))
        self.assertEqual(simulation.state["completions"][0]["active_service_minutes"], 10)

    def test_late_start_never_calls_early(self):
        simulation = Simulation(simple(actual_start=at(12), actions=(Action(at(-1), "delay", payload={"minutes": 12}),)), 1)
        simulation.run()
        calls = [parse_time(e.occurred_at) for e in simulation.events if e.event_type == "CALLED"]
        self.assertEqual(min(calls), at(12))
        self.assertEqual(snapshot(simulation.events, "p0", at(5))["features"]["known_delay_minutes"], 12)

    def test_early_close_finishes_active_but_censors_waiting(self):
        simulation = Simulation(simple(actions=(Action(at(1), "close"),)), 1)
        simulation.run()
        self.assertEqual(simulation.state["patients"]["p0"]["status"], "completed")
        self.assertEqual(simulation.state["patients"]["p1"]["status"], "session_closed")
        row = training_row(simulation.events, "p1", at(0), simulation.now)
        self.assertEqual(row["target"]["outcome_status"], "session_closed")
        self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_doctor_replacement_on_idle_room(self):
        simulation = Simulation(simple(count=1, actions=(Action(at(-0.5), "change_doctor", payload={"room_id": "room-1", "doctor_id": "d2"}),)), 1)
        simulation.run()
        self.assertEqual(simulation.state["completions"][0]["doctor_id"], "d2")
        self.assertEqual(simulation.state["completions"][0]["active_service_minutes"], 4)

    def test_busy_doctor_replacement_is_rejected(self):
        simulation = Simulation(simple(actions=(Action(at(1), "change_doctor", payload={"room_id": "room-1", "doctor_id": "d2"}),)), 1)
        with self.assertRaises(ValueError):
            simulation.run()
        validate_state(simulation.state)

    def test_multiple_rooms_do_not_double_serve(self):
        simulation = Simulation(simple(count=4, rooms=2), 1)
        simulation.run()
        calls = [e for e in simulation.events if e.event_type == "CALLED"]
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[0].occurred_at, calls[1].occurred_at)
        self.assertEqual(len({e.encounter_id for e in calls}), 4)
        self.assertEqual(len(simulation.state["completions"]), 4)

    def test_mass_check_in(self):
        scenario = simple(actual_start=at(5))
        scenario = replace(scenario, patients=tuple(replace(p, check_in_at=None) for p in scenario.patients),
                           actions=(Action(at(0), "mass_check_in", payload={"encounter_ids": ["p0", "p1", "p2"]}),))
        simulation = Simulation(scenario, 1)
        simulation.advance_to(at(0))
        self.assertEqual(len(effective_queue(simulation.state)), 3)
        self.assertEqual(len({p["checked_in_at"] for p in simulation.state["patients"].values()}), 1)

    def test_walk_in_is_not_known_before_arrival(self):
        scenario = simple()
        walk_in = replace(scenario.patients[-1], registration_type="walk_in", arrived_at=at(5), check_in_at=at(5))
        simulation = Simulation(replace(scenario, patients=(*scenario.patients[:-1], walk_in)), 1)
        simulation.run()
        with self.assertRaises(ValueError):
            snapshot(simulation.events, walk_in.encounter_id, at(4))
        self.assertEqual(snapshot(simulation.events, walk_in.encounter_id, at(6))["status"], "waiting")

    def test_feature_snapshot_does_not_change_with_future_truth(self):
        first, second = Simulation(simple(mean=3, std=1), 1), Simulation(simple(mean=20, std=8), 9)
        first.run()
        second.run()
        # Historical mean stays fixed; unobserved future service distribution differs.
        self.assertEqual(snapshot(first.events, "p1", at(-0.5))["features"],
                         snapshot(second.events, "p1", at(-0.5))["features"])
        prefix = tuple(e for e in first.events if parse_time(e.recorded_at) <= at(1))
        self.assertEqual(snapshot(first.events, "p1", at(1)), snapshot(prefix, "p1", at(1)))

    def test_feature_allowlist_and_no_private_duration_before_completion(self):
        simulation = Simulation(simple(), 1)
        simulation.run()
        row = training_row(simulation.events, "p2", at(1), simulation.now)
        self.assertEqual(set(row["features"]), set(FEATURE_NAMES))
        self.assertIsNone(row["features"]["recent_service_mean_minutes"])
        self.assertNotIn("remaining_wait_minutes", row["features"])
        self.assertNotIn("next_called_at", row["features"])
        self.assertNotIn("seed", row["features"])
        self.assertEqual(row["target"]["remaining_wait_minutes"], 19)
        for event in simulation.events:
            if event.event_type == "SERVICE_STARTED":
                self.assertNotIn("remaining", event.event_payload)
                self.assertIsNone(event.event_payload["patient"]["service_ended_at"])

    def test_recent_durations_use_only_received_completed_services(self):
        simulation = Simulation(simple(delayed=(("SERVICE_COMPLETED", 180),)), 1)
        simulation.run()
        self.assertIsNone(snapshot(simulation.events, "p2", at(11))["features"]["recent_service_mean_minutes"])
        self.assertEqual(snapshot(simulation.events, "p2", at(14))["features"]["recent_service_mean_minutes"], 10)

    def test_out_of_order_delivery_is_buffered_not_leaked(self):
        simulation = Simulation(simple(delayed=(("CALLED", 180),)), 1)
        simulation.run()
        visible = snapshot(simulation.events, "p0", at(1))
        self.assertEqual(visible["status"], "waiting")
        self.assertEqual(snapshot(simulation.events, "p0", at(4))["status"], "in_service")
        row = training_row(simulation.events, "p0", at(1), simulation.now)
        self.assertEqual(row["target"]["outcome_status"], "already_called_before_snapshot")
        self.assertIsNone(row["target"]["remaining_wait_minutes"])
        self.assertFalse(row["eligible_for_training"])

    def test_partial_observation_does_not_set_zero(self):
        simulation = Simulation(simple(), 1)
        simulation.advance_to(at(2))
        row = training_row(simulation.events, "p2", at(1), at(2))
        self.assertFalse(row["target"]["outcome_observed"])
        self.assertIsNone(row["target"]["next_called_at"])
        self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_sessions_are_isolated_and_mixed_replay_rejected(self):
        first_scenario = simple()
        second_scenario = replace(first_scenario, session=replace(first_scenario.session, session_id="second-session"))
        first, second = Simulation(first_scenario, 1), Simulation(second_scenario, 1)
        original = second.state
        first.run()
        self.assertEqual(second.state, original)
        second.run()
        self.assertNotEqual(first.run_id, second.run_id)
        self.assertTrue(set(e.event_id for e in first.events).isdisjoint(e.event_id for e in second.events))
        with self.assertRaises(ValueError):
            replay((*first.events, *second.events))

    def test_replay_matches_exact_final_state_from_json(self):
        for name in "ABC":
            simulation = Simulation(preset(name), 42)
            simulation.run()
            serialized = json.loads(canonical([e.to_dict() for e in simulation.events]))
            self.assertEqual(replay(serialized), simulation.state)
            self.assertEqual(replay(serialized, as_of=simulation.now, knowledge=True), simulation.state)

    def test_duplicate_missing_and_tampered_events_rejected(self):
        simulation = Simulation(simple(), 1)
        simulation.run()
        with self.assertRaises(ValueError):
            replay((*simulation.events, simulation.events[-1]))
        with self.assertRaises(ValueError):
            replay(simulation.events[1:])
        event = simulation.events[0].to_dict()
        event["data_origin"] = "real"
        with self.assertRaises(ValueError):
            Event(**event)

    def test_export_is_local_replayable_and_never_overwrites(self):
        simulation = Simulation(preset("C"), 42)
        simulation.run()
        with tempfile.TemporaryDirectory() as directory:
            destination, report = export_run(simulation, Path(directory))
            events = [json.loads(line) for line in (destination / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(replay(events), simulation.state)
            manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["data_origin"], "synthetic")
            self.assertEqual(report["status_counts"], {"cancelled": 1, "completed": 7})
            before = (destination / "events.jsonl").read_bytes()
            with self.assertRaises(FileExistsError):
                export_run(simulation, Path(directory))
            self.assertEqual((destination / "events.jsonl").read_bytes(), before)

    def test_no_model_or_global_random_dependency(self):
        import houanxin.engine as engine
        tree = ast.parse(Path(engine.__file__).read_text(encoding="utf-8"))
        imports = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
        imports += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        self.assertFalse(any(any(word in item for word in ("lightgbm", "sklearn", "shap", "predictor")) for item in imports))
        with patch("random.random", side_effect=AssertionError("Global RNG must not be used")):
            first, second = Simulation(preset("A"), 42), Simulation(preset("A"), 42)
            first.run()
            second.run()
            self.assertEqual(first.events, second.events)

    def test_external_state_mutation_cannot_change_engine(self):
        simulation = Simulation(simple(), 1)
        state = simulation.state
        state["patients"]["p0"]["status"] = "completed"
        events = simulation.events
        events[0].event_payload["session"]["closed"] = True
        self.assertEqual(simulation.state["patients"]["p0"]["status"], "registered")
        self.assertFalse(simulation.state["session"]["closed"])

    def test_training_rows_nonnegative_and_censoring_explicit(self):
        simulation = Simulation(preset("C"), 42)
        simulation.run()
        rows = generate_rows(simulation.events, simulation.now)
        self.assertTrue(rows)
        self.assertTrue(any(not r["target"]["outcome_observed"] for r in rows))
        for row in rows:
            self.assertEqual(row["data_origin"], "synthetic")
            if row["target"]["outcome_observed"]:
                self.assertGreaterEqual(row["target"]["remaining_wait_minutes"], 0)
            else:
                self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_presets_valid_across_many_seeds(self):
        for seed in range(50):
            simulation = Simulation(preset("C"), seed)
            simulation.run()
            self.assertEqual(sum(p["status"] == "completed" for p in simulation.state["patients"].values()), 7)
            self.assertEqual(sum(e.event_type == "RECHECKED_IN" for e in simulation.events), 1)

    def test_cancelled_patient_is_not_revived_by_scheduled_arrival(self):
        scenario = simple()
        late = replace(scenario.patients[-1], arrived_at=at(5), check_in_at=at(6))
        scenario = replace(scenario, patients=(*scenario.patients[:-1], late),
                           actions=(Action(at(1), "cancel", late.encounter_id),))
        simulation = Simulation(scenario, 1)
        simulation.run()
        self.assertEqual(simulation.state["patients"][late.encounter_id]["status"], "cancelled")
        self.assertEqual(simulation.state["patients"][late.encounter_id]["calls"], [])

    def test_outcome_not_received_by_cutoff_is_not_available(self):
        simulation = Simulation(simple(delayed=(("CALLED", 180),)), 1)
        simulation.run()
        row = training_row(simulation.events, "p0", at(1), at(2))
        self.assertEqual(row["target"]["outcome_status"], "not_observed")
        self.assertIsNone(row["target"]["remaining_wait_minutes"])

    def test_cancel_in_service_is_rejected(self):
        simulation = Simulation(simple(actions=(Action(at(1), "cancel", "p0"),)), 1)
        with self.assertRaises(ValueError):
            simulation.run()
        self.assertEqual(simulation.state["patients"]["p0"]["status"], "in_service")

    def test_utc_and_explicit_offset_represent_same_clock(self):
        simulation = Simulation(simple(), 1)
        simulation.run()
        self.assertEqual(snapshot(simulation.events, "p1", at(1)),
                         snapshot(simulation.events, "p1", parse_time("2026-11-06T01:01:00+00:00")))

    def test_session_load_uses_only_known_queue_and_active_services(self):
        simulation = Simulation(simple(), 1)
        simulation.run()
        self.assertEqual(snapshot(simulation.events, "p2", at(1))["features"]["session_load"], 3)


if __name__ == "__main__":
    unittest.main()
