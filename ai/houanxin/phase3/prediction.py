"""Load fixed Phase 2 artifacts once. No fitting, policy selection or future truth."""

import hashlib
import json
import logging

from ..features import snapshot_from_state
from ..replay import effective_queue
from ..phase2.learning import load_bundle, predict_bundle
from ..phase2.rules import ESTIMATOR_SHA256, estimate, observed_inputs
from .config import utc_now

RULE_VERSION = "rules-v1:observed-state-to-legacy-1"


class Predictor:
    def __init__(self, folder, model_names=("lightgbm", "random_forest"), threads=None):
        self.bundles, self.status = {}, {}
        self.categories = {}
        try:
            manifest = json.loads((folder / "selection.json").read_text(encoding="utf-8"))
            contract = json.loads((folder / "feature-contract.json").read_text(encoding="utf-8"))
            self.categories = contract["category_values"]
        except (OSError, ValueError, KeyError):
            manifest = {"model_files": {}}
        for name in ("lightgbm", "random_forest"):
            if name not in model_names:
                self.status[name] = {"status": "disabled", "version": None, "sha256": None}
                continue
            try:
                path = folder / f"{name}.joblib"
                artifact_hash = hashlib.sha256(path.read_bytes()).hexdigest()
                if artifact_hash != manifest["model_files"][path.name]:
                    raise ValueError("Model artifact checksum differs")
                bundle = load_bundle(path)
                if threads is not None:
                    # Inference thread count only; no weights or training settings change.
                    bundle["model"].set_params(n_jobs=threads)
                self.bundles[name] = bundle
                self.status[name] = {"status": "loaded", "version": bundle["model_version"], "sha256": artifact_hash}
            except Exception as error:
                logging.getLogger(__name__).warning("%s unavailable: %s", name, type(error).__name__)
                self.status[name] = {"status": "unavailable", "version": None, "sha256": None}
        self.status["rules"] = {"status": "loaded", "version": RULE_VERSION, "sha256": ESTIMATOR_SHA256}

    def compute(self, state, at, version, *, stale=False):
        records, eligible, feature_rows = {}, [], []
        for patient in effective_queue(state):
            encounter = patient["encounter_id"]
            features = snapshot_from_state(state, encounter, at)["features"]
            entry = {"features": features, "models": {}, "primary": {"status": "unavailable", "minutes": None,
                     "source": "unavailable", "model_version": None, "generated_at": utc_now(),
                     "prediction_at": at.isoformat(timespec="microseconds"), "state_version": version,
                     "known_event_sequence": state["last_sequence"], "reason": None, "data_origin": "synthetic"}}
            records[encounter] = entry
            primary = entry["primary"]
            if stale:
                primary.update(status="stale", reason="事件資料同步延遲，暫不顯示有效等待預估")
                continue
            if len(state["rooms"]) != 1 or features["effective_waiting_count"] > 60 or not features["historical_service_mean_minutes"]:
                primary.update(status="insufficient_data", reason="資料不足或超出此模型支援範圍")
                continue
            try:
                raw = observed_inputs(state, features)
                rule = estimate(raw, patient["ticket"])["expected"]
                entry["models"]["rules"] = {"minutes": rule, "model_version": RULE_VERSION}
            except (ValueError, TypeError, KeyError):
                primary.update(status="insufficient_data", reason="無法建立有效的候診特徵")
                continue
            primary.update(status="fallback", minutes=rule, source="rules_fallback", model_version=RULE_VERSION,
                           reason="AI 模型不可用，使用已驗證的原始規則備援")
            if any(features[name] not in self.categories.get(name, ()) for name in ("doctor_id", "department", "session_period")):
                primary["reason"] = "醫師或門診類別超出已訓練範圍，使用原始規則備援"
                continue
            eligible.append(encounter)
            feature_rows.append(features)
        if feature_rows:
            for name, bundle in self.bundles.items():
                try:
                    values = predict_bundle(bundle, feature_rows)
                    for encounter, value in zip(eligible, values):
                        entry = records[encounter]
                        entry["models"][name] = {"minutes": float(value), "model_version": bundle["model_version"]}
                        if name == "lightgbm":
                            entry["primary"].update(status="valid", minutes=float(value), source="lightgbm",
                                                     model_version=bundle["model_version"], reason=None)
                except Exception as error:
                    logging.getLogger(__name__).warning("%s inference failed: %s", name, type(error).__name__)
        return records
