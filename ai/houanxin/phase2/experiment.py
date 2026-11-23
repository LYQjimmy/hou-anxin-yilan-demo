"""Local-only generate -> train/lock -> once-only test evaluation workflow."""

from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import statistics
import time
import numpy as np

from ..replay import replay
from ..schemas import parse_time
from .dataset import file_hash, load_rows, write_json
from .evaluation import entity_results, grouped_summary, summary
from .learning import load_bundle, predict_bundle, train_models, versions
from .reporting import charts, write_report
from .rules import estimate, observed_inputs


def source_hashes(root):
    files = [p for folder in ("houanxin", "tests", "scripts") for p in (Path(root) / folder).rglob("*")
             if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".json", ".mjs"}]
    files += [Path(root) / "requirements-phase2.txt"]
    return {str(p.relative_to(root)).replace("\\", "/"): file_hash(p) for p in files}


def peak_memory_mib():
    if platform.system() != "Windows":
        return None
    import ctypes
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = wintypes.HANDLE
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    if not query(current(), ctypes.byref(counters), counters.cb):
        raise OSError("Cannot measure process peak working set")
    return counters.PeakWorkingSetSize / (1024 * 1024)


def verify_dataset_files(folder):
    folder = Path(folder)
    manifest = json.loads((folder / "split-manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        if file_hash(folder / name) != expected:
            raise ValueError(f"Dataset integrity mismatch: {name}")
    return manifest


def train(root, name, *, seed=20261107, threads=4, smoke=False):
    root = Path(root)
    folder, model_dir = root / "data" / "phase2" / name, root / "models" / name
    # Integrity hashes read bytes; no test/ood rows/labels are parsed by training.
    manifest = verify_dataset_files(folder)
    started = time.perf_counter()
    train_rows = load_rows(folder / "train.jsonl")
    validation = load_rows(folder / "validation.jsonl")
    result = train_models(train_rows, validation, model_dir, seed=seed, threads=threads, smoke=smoke, experiment=name)
    write_json(model_dir / "provenance.json", {"dataset_manifest_sha256": file_hash(folder / "split-manifest.json"),
               "source_sha256": source_hashes(root), "versions": versions(), "experiment": name,
               "locked_at_utc": datetime.now(timezone.utc).isoformat(), "test_labels_read": False,
               "total_training_pipeline_seconds": time.perf_counter() - started,
               "process_peak_working_set_mib": peak_memory_mib(), "generator_settings": manifest["settings"]})
    return result


def evaluate(root, name):
    root = Path(root)
    folder, model_dir, result_dir = root / "data" / "phase2" / name, root / "models" / name, root / "results" / name
    manifest = verify_dataset_files(folder)
    selection = json.loads((model_dir / "selection.json").read_text(encoding="utf-8"))
    provenance = json.loads((model_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance["dataset_manifest_sha256"] != file_hash(folder / "split-manifest.json"):
        raise ValueError("Training/evaluation dataset version differs")
    for filename, expected in selection["model_files"].items():
        if file_hash(model_dir / filename) != expected:
            raise ValueError("Model changed after validation selection")
    # An existing evaluation is never silently rerun/replaced. Test outcomes are
    # read only after the selection/model hashes have been locked on disk.
    result_dir.mkdir(parents=True, exist_ok=False)
    write_json(result_dir / "evaluation-lock.json", {"selection_sha256": file_hash(model_dir / "selection.json"),
               "provenance_sha256": file_hash(model_dir / "provenance.json"), "test_used_for_tuning": False,
               "started_at_utc": datetime.now(timezone.utc).isoformat(), "model_files": selection["model_files"]})
    bundles = {m: load_bundle(model_dir / f"{m}.joblib") for m in ("random_forest", "lightgbm")}
    evaluated, public_metrics, timing = {}, {}, {"training": provenance}
    for split in ("test", "ood"):
        rows_all = load_rows(folder / f"{split}.jsonl")
        rows = [r for r in rows_all if r["eligible_for_training"]]
        del rows_all
        predictions = {"rules": np.array([r["baseline"]["expected"] for r in rows])}
        timing[split] = {"observed_snapshots": len(rows)}
        for model, bundle in bundles.items():
            start = time.perf_counter()
            predictions[model] = predict_bundle(bundle, [r["features"] for r in rows])
            elapsed = time.perf_counter() - start
            timing[split][model] = {"batch_seconds": elapsed, "microseconds_per_row": elapsed / len(rows) * 1e6}
        data = {"summary": summary(rows, predictions), "groups": grouped_summary(rows, predictions)}
        public_metrics[split] = data
        evaluated[split] = {**data, "rows": rows, "predictions": predictions}
        with (result_dir / f"{split}-predictions.jsonl").open("x", encoding="utf-8") as file:
            for i, row in enumerate(rows):
                record = {"metadata": row["metadata"], "actual_wait_minutes": row["target"]["remaining_wait_minutes"],
                          "predicted_minutes": {m: float(p[i]) for m, p in predictions.items()}, "data_origin": "synthetic"}
                file.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        for entity in ("encounter_id", "session_id"):
            with (result_dir / f"{split}-{entity}-metrics.jsonl").open("x", encoding="utf-8") as file:
                for record in entity_results(rows, predictions, entity):
                    file.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        print(f"{split}: {data['summary']['counts']}; equal-encounter MAE " +
              str({m: round(v['mae'], 4) for m, v in data['summary']['levels']['encounter'].items()}), flush=True)
    sample = evaluated["test"]["rows"][0]
    meta = sample["metadata"]
    events = load_rows(folder / "sessions" / meta["session_id"] / "events.jsonl")
    state = replay(events, as_of=parse_time(meta["prediction_at"]), knowledge=True)
    clinic = observed_inputs(state, sample["features"])
    ticket = state["patients"][meta["encounter_id"]]["ticket"]
    assert estimate(clinic, ticket)["expected"] == sample["baseline"]["expected"]
    timing["single_snapshot_median_ms"] = {}
    for model in ("rules", "random_forest", "lightgbm"):
        times = []
        for _ in range(30):
            start = time.perf_counter()
            if model == "rules":
                estimate(clinic, ticket)
            else:
                predict_bundle(bundles[model], [sample["features"]])
            times.append((time.perf_counter() - start) * 1000)
        timing["single_snapshot_median_ms"][model] = statistics.median(times)
    timing["single_benchmark_note"] = "Same observed snapshot; ML includes validation/preprocessing; rules takes already adapted visible state; neither includes event replay or HTTP."
    timing["process_peak_working_set_mib"] = peak_memory_mib()
    inference = {"data_origin": "synthetic", "features": sample["features"],
                 "predictions_minutes": {m: float(predict_bundle(b, [sample["features"]])[0]) for m, b in bundles.items()},
                 "rules_minutes": sample["baseline"]["expected"], "actual_minutes_for_audit_only": sample["target"]["remaining_wait_minutes"],
                 "model_loaded_from_disk": True}
    write_json(model_dir / "inference-example.json", sample["features"])
    write_json(result_dir / "inference-test.json", inference)
    write_json(result_dir / "metrics.json", public_metrics)
    write_json(result_dir / "performance.json", timing)
    importance = json.loads((model_dir / "feature-importance.json").read_text(encoding="utf-8"))
    charts(result_dir / "figures", evaluated, importance)
    preservation = {"status": "See final preservation-check.json; evaluated separately after all source edits."}
    write_report(result_dir / "report.md", public_metrics, manifest, selection, importance, timing, inference, preservation)
    write_json(result_dir / "result-manifest.json", {"experiment": name, "versions": versions(),
               "dataset_manifest_sha256": file_hash(folder / "split-manifest.json"),
               "files": {str(p.relative_to(result_dir)).replace("\\", "/"): file_hash(p) for p in result_dir.rglob("*") if p.is_file()}})
    return public_metrics
