"""Train-only preprocessing, bounded CPU models and strict saved-model inference."""

import importlib.metadata
import math
from pathlib import Path
import platform
import time
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder

from ..features import FEATURE_NAMES
from . import GENERATOR_VERSION, VERSION
from .dataset import file_hash, write_json
from .evaluation import metrics, weights

CATEGORICAL = ("session_period", "department", "doctor_id")
NUMERIC = tuple(name for name in FEATURE_NAMES if name not in CATEGORICAL)
PACKAGES = ("numpy", "pandas", "scikit-learn", "lightgbm", "joblib", "matplotlib")


def versions():
    return {"python": platform.python_version(), **{name: importlib.metadata.version(name) for name in PACKAGES}}


def feature_frame(records):
    clean = []
    for record in records:
        if set(record) != set(FEATURE_NAMES):
            raise ValueError("Exactly the sixteen contract features are required; labels/metadata forbidden")
        row = {}
        for name in FEATURE_NAMES:
            value = record[name]
            if name in CATEGORICAL:
                if value is not None and not isinstance(value, str):
                    raise ValueError(f"Invalid categorical feature: {name}")
                row[name] = value if value else "__MISSING__"
            elif value is None or isinstance(value, (float, np.floating)) and math.isnan(value):
                row[name] = np.nan
            else:
                if not isinstance(value, (int, float, bool, np.number)) or not math.isfinite(value) or value < 0:
                    raise ValueError(f"Invalid numeric feature: {name}")
                if name == "known_paused" and value not in (0, 1):
                    raise ValueError("known_paused must be boolean/0/1")
                row[name] = float(value)
        clean.append(row)
    return pd.DataFrame(clean, columns=FEATURE_NAMES)


def new_preprocessor():
    return ColumnTransformer([
        ("num", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True), list(NUMERIC)),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float32), list(CATEGORICAL)),
    ], sparse_threshold=0)


def clean_predictions(values):
    result = np.maximum(0.0, np.asarray(values, dtype=float))
    if not np.isfinite(result).all():
        raise ValueError("Non-finite model prediction")
    return result


def predict_bundle(bundle, records):
    if tuple(bundle["feature_names"]) != FEATURE_NAMES:
        raise ValueError("Model feature contract mismatch")
    frame = feature_frame(records)
    if frame.empty:
        return np.empty(0)
    matrix = bundle["preprocessor"].transform(frame).astype(np.float32)
    return clean_predictions(bundle["model"].predict(matrix))


def load_bundle(path):
    # Local joblib artifacts only. Never load an untrusted uploaded pickle.
    bundle = joblib.load(Path(path))
    if bundle.get("data_origin") != "synthetic" or tuple(bundle.get("feature_names", ())) != FEATURE_NAMES:
        raise ValueError("Unsupported model/source contract")
    runtime = versions()
    for name in ("scikit-learn", "lightgbm", "numpy", "joblib"):
        if bundle["versions"][name] != runtime[name]:
            raise ValueError(f"Runtime version differs from saved model: {name}")
    return bundle


def train_models(train_rows, validation_rows, model_dir, *, seed=20261107, threads=4, smoke=False, experiment="phase2"):
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=False)
    train = [r for r in train_rows if r["eligible_for_training"]]
    valid = [r for r in validation_rows if r["eligible_for_training"]]
    if not train or not valid:
        raise ValueError("Observed train and validation rows required")
    if {r["metadata"]["session_id"] for r in train} & {r["metadata"]["session_id"] for r in valid}:
        raise ValueError("Training and validation sessions overlap")
    pre = new_preprocessor()
    x = pre.fit_transform(feature_frame([r["features"] for r in train])).astype(np.float32)
    xv = pre.transform(feature_frame([r["features"] for r in valid])).astype(np.float32)
    y = np.array([r["target"]["remaining_wait_minutes"] for r in train])
    yv = np.array([r["target"]["remaining_wait_minutes"] for r in valid])
    wt, wv = weights(train) * len(train), weights(valid)
    candidates = {
        "random_forest": [dict(n_estimators=24 if smoke else 100, max_depth=d, min_samples_leaf=leaf,
                               max_features=.9, max_samples=.8, bootstrap=True, random_state=seed, n_jobs=threads)
                          for d, leaf in ([(8, 4)] if smoke else [(12, 12), (16, 24)])],
        "lightgbm": [dict(n_estimators=80 if smoke else 600, learning_rate=.05, num_leaves=leaves,
                          max_depth=8, min_child_samples=12 if smoke else 50, reg_alpha=.2, reg_lambda=5.0,
                          colsample_bytree=.9, subsample=1.0, objective=objective, metric="l1", random_state=seed,
                          n_jobs=threads, device_type="cpu", deterministic=True, force_col_wise=True, verbosity=-1)
                     for objective in ("regression", "regression_l1") for leaves in ([15] if smoke else [15, 31])],
    }
    # This plan is written before any candidate is fitted or validation result inspected.
    write_json(model_dir / "training-plan.json", {"candidates": candidates, "selection_metric": "encounter-balanced validation MAE",
               "seed": seed, "threads": threads, "test_used_for_selection": False, "refit_train_plus_validation": False,
               "early_stopping_rounds": 30, "preprocessing_fit_split": "train", "sample_weight": "equal total weight per encounter"})
    ledger, chosen, bundles = [], {}, {}
    for name, configurations in candidates.items():
        best = None
        for i, config in enumerate(configurations):
            estimator = RandomForestRegressor(**config) if name == "random_forest" else lgb.LGBMRegressor(**config)
            started = time.perf_counter()
            if name == "lightgbm":
                estimator.fit(x, y, sample_weight=wt, eval_X=xv, eval_y=yv, eval_sample_weight=[wv * len(valid)],
                              eval_metric="l1", callbacks=[lgb.early_stopping(30, first_metric_only=False, verbose=False)])
            else:
                estimator.fit(x, y, sample_weight=wt)
            elapsed = time.perf_counter() - started
            vp = clean_predictions(estimator.predict(xv))
            score = metrics(yv, vp, wv)
            record = {"model": name, "candidate": i, "params": config, "training_seconds": elapsed,
                      "best_iteration": int(getattr(estimator, "best_iteration_", 0) or 0), "validation": score,
                      "train": metrics(y, clean_predictions(estimator.predict(x)), weights(train))}
            ledger.append(record)
            print(f"{name} candidate {i}: validation MAE={score['mae']:.4f}; fit={elapsed:.2f}s", flush=True)
            if best is None or score["mae"] < best[0]:
                best = (score["mae"], estimator, record)
        _, estimator, record = best
        bundle = {"model": estimator, "preprocessor": pre, "feature_names": FEATURE_NAMES,
                  "model_version": f"{VERSION}:{experiment}:{name}", "generator_version": GENERATOR_VERSION,
                  "data_origin": "synthetic", "versions": versions()}
        path = model_dir / f"{name}.joblib"
        joblib.dump(bundle, path, compress=3)
        reloaded = load_bundle(path)
        np.testing.assert_allclose(predict_bundle(reloaded, [r["features"] for r in valid[:25]]),
                                   predict_bundle(bundle, [r["features"] for r in valid[:25]]), rtol=0, atol=1e-12)
        if name == "lightgbm":
            estimator.booster_.save_model(str(model_dir / "lightgbm.txt"))
            native = lgb.Booster(model_file=str(model_dir / "lightgbm.txt"))
            np.testing.assert_allclose(clean_predictions(native.predict(xv[:25])), clean_predictions(estimator.predict(xv[:25])), rtol=0, atol=1e-10)
        bundles[name], chosen[name] = bundle, record
    joblib.dump(pre, model_dir / "preprocessing.joblib", compress=3)
    expanded = pre.get_feature_names_out().tolist()
    contract = {"schema_version": "1.0", "input_feature_names": list(FEATURE_NAMES), "numeric": list(NUMERIC),
                "categorical": list(CATEGORICAL), "expanded_feature_names": expanded,
                "category_values": {name: values.tolist() for name, values in zip(CATEGORICAL, pre.named_transformers_["cat"].categories_)},
                "numeric_medians": dict(zip(NUMERIC, pre.named_transformers_["num"].statistics_.tolist())),
                "missing": "train-only numeric median plus missing indicators; categorical __MISSING__; unknown category all-zero one-hot",
                "target": "minutes to next CALLED in the same observed queue episode", "clip_prediction_minimum": 0,
                "data_origin": "synthetic", "generator_version": GENERATOR_VERSION}
    write_json(model_dir / "feature-contract.json", contract)
    importance = explain_validation(bundles["lightgbm"], valid, seed)
    write_json(model_dir / "feature-importance.json", importance)
    write_json(model_dir / "selection.json", {"selected": chosen, "candidates": ledger, "versions": versions(),
               "model_version": VERSION, "generator_version": GENERATOR_VERSION, "test_used_for_selection": False,
               "validation_rows": len(valid), "training_rows": len(train),
               "model_files": {p.name: file_hash(p) for p in model_dir.iterdir() if p.suffix in {".joblib", ".txt"}}})
    return chosen


def explain_validation(bundle, rows, seed):
    # This diagnostic does not alter training/selection. It is not causal evidence.
    pre, model = bundle["preprocessor"], bundle["model"]
    names = pre.get_feature_names_out()
    gain = model.booster_.feature_importance(importance_type="gain")
    totals = dict.fromkeys(FEATURE_NAMES, 0.0)
    for name, value in zip(names, gain):
        for feature in FEATURE_NAMES:
            if name == f"num__{feature}" or name == f"num__missingindicator_{feature}" or name.startswith(f"cat__{feature}_"):
                totals[feature] += float(value)
                break
    scale = sum(totals.values()) or 1
    shares = {key: value / scale for key, value in sorted(totals.items(), key=lambda item: -item[1])}
    rng = np.random.default_rng(seed)
    # Evaluate on every validation snapshot with equal-encounter weighting.
    frame = feature_frame([r["features"] for r in rows])
    y = np.array([r["target"]["remaining_wait_minutes"] for r in rows])
    w = weights(rows)
    base = metrics(y, predict_bundle(bundle, [r["features"] for r in rows]), w)["mae"]
    permuted = frame.copy()
    permuted["doctor_id"] = rng.permutation(permuted["doctor_id"].to_numpy())
    shuffled = metrics(y, clean_predictions(model.predict(pre.transform(permuted).astype(np.float32))), w)["mae"]
    unknown = frame.copy()
    unknown["doctor_id"] = "unseen-doctor-diagnostic"
    erased = metrics(y, clean_predictions(model.predict(pre.transform(unknown).astype(np.float32))), w)["mae"]
    return {"gain_share": shares, "validation_mae": base, "shuffled_doctor_id_mae": shuffled,
            "unknown_doctor_id_mae": erased, "clinic_id_is_feature": False,
            "warning": "特徵重要性不是因果關係；相關特徵可分攤重要性，ID 診斷只反映此合成分布。"}
