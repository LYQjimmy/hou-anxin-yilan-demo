from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import joblib
import lightgbm as lgb
import numpy as np
from sklearn.ensemble import RandomForestRegressor

from houanxin.engine import Simulation
from houanxin.features import FEATURE_NAMES, snapshot, training_row
from houanxin.scenarios import preset
from houanxin.schemas import canonical, parse_time, stamp
from houanxin.phase2.cohort import audit_splits, build_scenario, chronological_split, seed_for
from houanxin.phase2.dataset import generate_dataset, join_outcomes, trajectory_hash, visible_snapshots
from houanxin.phase2.evaluation import metrics, weights, summary
from houanxin.phase2.learning import feature_frame, load_bundle, new_preprocessor, predict_bundle, train_models, versions
from houanxin.phase2.rules import ESTIMATOR_SHA256, estimate, observed_inputs


def simulation(name="C", seed=42):
    sim = Simulation(preset(name), seed)
    sim.run()
    return sim


class Phase2DataTests(unittest.TestCase):
    def test_original_24_golden_and_16_boundary_results(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "rules-baseline-inputs-v1.json").read_text(encoding="utf-8"))
        self.assertEqual(fixture["estimateFunctionSha256"], ESTIMATOR_SHA256)
        self.assertEqual(sum(r["kind"] == "original-24" for r in fixture["rows"]), 24)
        self.assertEqual(sum(r["kind"] == "boundary" for r in fixture["rows"]), 16)
        for case in fixture["rows"]:
            with self.subTest(ticket=case["ticket"], clinic=case["clinic"]["id"], kind=case["kind"]):
                self.assertEqual(estimate(case["clinic"], case["ticket"]), case["expected"])

    def test_incremental_features_and_targets_match_phase1(self):
        for family in "ABC":
            sim = simulation(family)
            rows = list(join_outcomes(visible_snapshots(sim.events, sim.now, 240), sim.events, sim.now))
            self.assertTrue(rows)
            for row in rows:
                meta = row["metadata"]
                reference = training_row(sim.events, meta["encounter_id"], parse_time(meta["prediction_at"]), sim.now)
                self.assertEqual(row["features"], reference["features"])
                self.assertEqual(row["target"], reference["target"])
                self.assertEqual(row["eligible_for_training"], reference["eligible_for_training"])

    def test_prefix_only_and_no_future_feature_dependency(self):
        sim = simulation("B")
        cutoff = parse_time(sim.events[0].occurred_at) + timedelta(minutes=10)
        before = list(visible_snapshots(sim.events, cutoff, 60))
        prefix = [e for e in sim.events if parse_time(e.occurred_at) <= cutoff]
        after = list(visible_snapshots(prefix, cutoff, 60))
        self.assertTrue(before)
        self.assertEqual(before, after)
        for row in before:
            known = sim.events[:row["metadata"]["known_event_sequence"]]
            moment = parse_time(row["metadata"]["prediction_at"])
            self.assertTrue(all(parse_time(e.recorded_at) <= moment and parse_time(e.occurred_at) <= moment for e in known))

    def test_future_service_distribution_does_not_enter_preopening_snapshots(self):
        scenario = preset("B")
        changed_doctor = replace(scenario.session.doctors[0], mean_minutes=30, std_minutes=20)
        changed = replace(scenario, session=replace(scenario.session, doctors=(changed_doctor,)))
        cutoff = scenario.session.scheduled_start
        a, b = Simulation(scenario, 1), Simulation(changed, 1)
        a.run(); b.run()
        ra, rb = list(visible_snapshots(a.events, cutoff)), list(visible_snapshots(b.events, cutoff))
        self.assertEqual([r["features"] for r in ra], [r["features"] for r in rb])
        self.assertEqual([r["baseline"] for r in ra], [r["baseline"] for r in rb])

    def test_fixed_seed_same_scenario_events_and_rows(self):
        config1, seed1, meta1 = build_scenario(7, 901, min_patients=5, max_patients=8)
        config2, seed2, meta2 = build_scenario(7, 901, min_patients=5, max_patients=8)
        self.assertEqual((config1, seed1, meta1), (config2, seed2, meta2))
        a, b = Simulation(config1, seed1), Simulation(config2, seed2)
        a.run(); b.run()
        self.assertEqual(canonical(a.events), canonical(b.events))
        self.assertEqual(list(join_outcomes(visible_snapshots(a.events, a.now), a.events, a.now)),
                         list(join_outcomes(visible_snapshots(b.events, b.now), b.events, b.now)))

    def test_three_way_split_by_entire_dates(self):
        records = [build_scenario(i, 901, min_patients=2, max_patients=3)[2] for i in range(50)]
        splits = chronological_split(records)
        self.assertEqual([sum(v == part for v in splits.values()) for part in ("train", "validation", "test")], [30, 10, 10])
        for day in {r["date"] for r in records}:
            self.assertEqual(len({splits[r["session_id"]] for r in records if r["date"] == day}), 1)
        self.assertEqual(len({r["config_seed"] for r in records}), 50)
        self.assertFalse({r["config_seed"] for r in records} & {r["service_seed"] for r in records})

    def test_dataset_export_reproducible_and_non_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ("one", "two")]
            with patch("builtins.print"):
                manifests = [generate_dataset(p, master=123, sessions=50, ood_sessions=2, min_patients=2, max_patients=3, interval_seconds=300) for p in paths]
            self.assertEqual(manifests[0], manifests[1])
            for file in manifests[0]["files"]:
                self.assertEqual((paths[0] / file).read_bytes(), (paths[1] / file).read_bytes())
            with self.assertRaises(FileExistsError):
                generate_dataset(paths[0], sessions=50)
            all_ids = {}
            for split in ("train", "validation", "test", "ood"):
                for line in (paths[0] / f"{split}.jsonl").read_text(encoding="utf-8").splitlines():
                    row = json.loads(line)
                    key = row["metadata"]["encounter_id"]
                    self.assertEqual(all_ids.setdefault(key, split), split)
                    self.assertEqual(set(row["features"]), set(FEATURE_NAMES))
                    self.assertEqual(row["data_origin"], "synthetic")

    def test_duplicate_run_session_seed_and_replay_rejected(self):
        records = [{"date": f"2026-01-0{i + 1}", "split": ["train", "validation", "test"][i],
                    "session_id": f"s{i}", "run_id": f"r{i}", "trajectory_hash": f"h{i}",
                    "config_seed": 10 + i, "service_seed": 20 + i} for i in range(3)]
        audit_splits(records)
        for key in ("session_id", "run_id", "trajectory_hash", "config_seed", "service_seed"):
            changed = deepcopy(records)
            changed[2][key] = changed[0][key]
            with self.assertRaises(ValueError):
                audit_splits(changed)

    def test_replay_trajectory_fingerprint_stable(self):
        events = simulation("A").events
        self.assertEqual(trajectory_hash(events), trajectory_hash([e.to_dict() for e in events]))

    def test_training_outcomes_cannot_extend_into_validation_time(self):
        records = [{"date": f"2026-01-0{i + 1}", "split": ["train", "validation", "test"][i],
                    "session_id": f"s{i}", "run_id": f"r{i}", "trajectory_hash": f"h{i}",
                    "config_seed": 10 + i, "service_seed": 20 + i,
                    "first_event_at": f"2026-01-0{i + 1}T08:00:00+08:00",
                    "observed_until": f"2026-01-0{i + 1}T18:00:00+08:00"} for i in range(3)]
        audit_splits(records)
        records[0]["observed_until"] = "2026-01-02T09:00:00+08:00"
        with self.assertRaises(ValueError):
            audit_splits(records)

    def test_censored_rows_keep_null_not_zero(self):
        sim = simulation("C")
        rows = list(join_outcomes(visible_snapshots(sim.events, sim.now, 60), sim.events, sim.now))
        censored = [r for r in rows if not r["eligible_for_training"]]
        self.assertTrue(any(r["target"]["outcome_status"] == "cancelled" for r in censored))
        for row in censored:
            self.assertIsNone(row["target"]["remaining_wait_minutes"])
            self.assertIsNone(row["target"]["next_called_at"])

    def test_partial_outcome_cutoff_and_late_receipt(self):
        sim = simulation("C")
        cutoff = sim.scenario.session.scheduled_start + timedelta(minutes=1)
        rows = list(join_outcomes(visible_snapshots(sim.events, cutoff, 30), sim.events, cutoff))
        for row in rows:
            reference = training_row(sim.events, row["metadata"]["encounter_id"], parse_time(row["metadata"]["prediction_at"]), cutoff)
            self.assertEqual(row["target"], reference["target"])

    def test_first_vs_dynamic_is_encounter_based(self):
        sim = simulation("C")
        rows = list(visible_snapshots(sim.events, sim.now, 30))
        seen = set()
        for row in rows:
            identifier = row["metadata"]["encounter_id"]
            self.assertEqual(row["metadata"]["prediction_kind"], "dynamic" if identifier in seen else "first")
            seen.add(identifier)

    def test_all_cohort_families_events_and_ood_seen(self):
        kinds, departments, doctors, clinics = set(), set(), set(), set()
        for i in range(80):
            config, seed, meta = build_scenario(i, 123, min_patients=8, max_patients=12)
            sim = Simulation(config, seed)
            sim.run()
            kinds.update(e.event_type for e in sim.events)
            departments.add(meta["department"]); doctors.add(meta["doctor_id"]); clinics.add(meta["clinic_id"])
        self.assertEqual((len(clinics), len(departments), len(doctors)), (8, 10, 40))
        self.assertTrue({"DOCTOR_PAUSED", "DOCTOR_RESUMED", "OVERDUE", "RECHECKED_IN", "PRIORITY_INSERTED", "MASS_CHECK_IN_COMPLETED", "SESSION_CLOSED", "DELAY_ANNOUNCED"} <= kinds)
        iid = build_scenario(1, 123)[2]
        ood = build_scenario(1, 123, ood=True)[2]
        for field in ("service_seed", "config_seed", "session_id", "doctor_id", "date"):
            self.assertNotEqual(iid[field], ood[field])

    def test_multi_room_baseline_rejected_explicitly(self):
        with self.assertRaises(ValueError):
            observed_inputs({"rooms": {"a": {}, "b": {}}}, {})


class Phase2ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sim = simulation("B")
        cls.rows = [r for r in join_outcomes(visible_snapshots(sim.events, sim.now, 120), sim.events, sim.now) if r["eligible_for_training"]]
        cls.records = [r["features"] for r in cls.rows]

    def test_contract_rejects_labels_extra_missing_bad_values(self):
        valid = self.records[0]
        for bad in ({**valid, "remaining_wait_minutes": 3}, {k: v for k, v in valid.items() if k != "doctor_id"},
                    {**valid, "effective_ahead": -1}, {**valid, "known_delay_minutes": float("inf")},
                    {**valid, "doctor_id": 123}, {**valid, "known_paused": 3}):
            with self.assertRaises(ValueError):
                feature_frame([bad])
        self.assertEqual(tuple(feature_frame([valid]).columns), FEATURE_NAMES)

    def test_preprocessing_fit_only_train_handles_missing_and_unknown(self):
        train = deepcopy(self.records[:20])
        for i, row in enumerate(train):
            row["recent_service_mean_minutes"] = None if i % 2 else 5.0
        pre = new_preprocessor()
        pre.fit(feature_frame(train))
        medians = pre.named_transformers_["num"].statistics_.copy()
        held = {**train[0], "doctor_id": "heldout-new-id", "department": None,
                "recent_service_mean_minutes": 1000000, "current_service_elapsed_minutes": None}
        transformed = pre.transform(feature_frame([held]))
        self.assertTrue(np.isfinite(transformed).all())
        np.testing.assert_array_equal(medians, pre.named_transformers_["num"].statistics_)
        self.assertNotIn("heldout-new-id", pre.named_transformers_["cat"].categories_[2])

    def test_save_load_predictions_equal_both_models_and_deterministic(self):
        pre = new_preprocessor()
        x = pre.fit_transform(feature_frame(self.records)).astype(np.float32)
        y = [r["target"]["remaining_wait_minutes"] for r in self.rows]
        for kind in ("rf", "lgbm"):
            def make():
                if kind == "rf":
                    return RandomForestRegressor(n_estimators=12, max_depth=5, min_samples_leaf=3, random_state=42, n_jobs=1)
                return lgb.LGBMRegressor(n_estimators=20, num_leaves=7, min_child_samples=3, random_state=42,
                                        n_jobs=1, deterministic=True, force_col_wise=True, verbosity=-1)
            first, second = make().fit(x, y), make().fit(x, y)
            np.testing.assert_array_equal(first.predict(x), second.predict(x))
            bundle = {"model": first, "preprocessor": pre, "feature_names": FEATURE_NAMES, "versions": versions(), "data_origin": "synthetic"}
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "model.joblib"
                joblib.dump(bundle, path)
                loaded = load_bundle(path)
                before, after = predict_bundle(bundle, self.records), predict_bundle(loaded, self.records)
                np.testing.assert_array_equal(before, after)
                self.assertTrue(np.isfinite(after).all() and (after >= 0).all())
                missing = {**self.records[0], "recent_service_mean_minutes": None, "doctor_id": "unseen"}
                self.assertGreaterEqual(predict_bundle(loaded, [missing])[0], 0)

    def test_model_version_contract_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.joblib"
            joblib.dump({"data_origin": "synthetic", "feature_names": ["future_target"]}, path)
            with self.assertRaises(ValueError):
                load_bundle(path)

    def test_training_workflow_selects_validation_and_is_reproducible(self):
        sim = simulation("A")
        train = [r for r in join_outcomes(visible_snapshots(sim.events, sim.now, 120), sim.events, sim.now) if r["eligible_for_training"]]
        with tempfile.TemporaryDirectory() as folder, patch("builtins.print"):
            directories = [Path(folder) / name for name in ("first", "repeat")]
            for directory in directories:
                train_models(train, self.rows, directory, seed=123, threads=2, smoke=True)
                selection = json.loads((directory / "selection.json").read_text(encoding="utf-8"))
                self.assertFalse(selection["test_used_for_selection"])
                self.assertEqual(selection["training_rows"], len(train))
            for name in ("random_forest", "lightgbm"):
                predictions = [predict_bundle(load_bundle(d / f"{name}.joblib"), self.records) for d in directories]
                np.testing.assert_allclose(predictions[0], predictions[1], rtol=0, atol=1e-10)

    def test_metrics_known_values_and_boundaries(self):
        score = metrics([0, 5, 10, 20], [0, 8, 5, 14])
        self.assertEqual(score["mae"], 3.5)
        self.assertAlmostEqual(score["rmse"], np.sqrt(17.5))
        self.assertEqual(score["hit_3"], .5)
        self.assertEqual(score["hit_5"], .75)
        self.assertEqual(score["underestimate_gt5"], .25)
        self.assertEqual(score["p90_absolute_error"], 6)

    def test_equal_encounter_and_session_weights(self):
        def row(s, p):
            return {"metadata": {"session_id": s, "encounter_id": p}}
        rows = [row("s1", "p1")] * 10 + [row("s1", "p2"), row("s2", "p3")]
        w = weights(rows, "encounter")
        self.assertAlmostEqual(w[:10].sum(), 1 / 3)
        self.assertAlmostEqual(w[10], 1 / 3)
        w = weights(rows, "session")
        self.assertAlmostEqual(w[:11].sum(), .5)
        self.assertAlmostEqual(w[11], .5)
        self.assertAlmostEqual(w[:10].sum(), .25)


if __name__ == "__main__":
    unittest.main()
