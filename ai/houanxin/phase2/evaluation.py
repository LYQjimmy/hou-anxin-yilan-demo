"""Metrics with snapshot, equal-encounter and equal-session weighting."""

from collections import Counter, defaultdict
import numpy as np


def weights(rows, level="encounter"):
    if level not in {"snapshot", "encounter", "session"}:
        raise ValueError("Unknown weighting level")
    keys = [(r["metadata"]["session_id"], r["metadata"]["encounter_id"]) for r in rows]
    counts = Counter(keys)
    patients = Counter(s for s, _ in counts)
    w = np.array([1.0 if level == "snapshot" else 1.0 / counts[key] /
                  (patients[key[0]] if level == "session" else 1) for key in keys])
    return w / w.sum() if len(w) else w


def metrics(actual, predicted, sample_weight=None):
    y, pred = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    if y.shape != pred.shape or not len(y) or not np.isfinite(y).all() or not np.isfinite(pred).all() or (y < 0).any() or (pred < 0).any():
        raise ValueError("Finite, aligned, non-negative outcomes/predictions required")
    w = np.ones(len(y)) / len(y) if sample_weight is None else np.asarray(sample_weight, dtype=float)
    if w.shape != y.shape or not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("Invalid weights")
    w = w / w.sum()
    signed, error = pred - y, np.abs(pred - y)
    order = np.argsort(error, kind="stable")
    p90 = error[order[min(len(y) - 1, np.searchsorted(np.cumsum(w[order]), .90))]]
    return {"mae": float(w @ error), "rmse": float(np.sqrt(w @ (error ** 2))),
            "hit_3": float(w @ (error <= 3)), "hit_5": float(w @ (error <= 5)),
            "p90_absolute_error": float(p90), "underestimate_gt5": float(w @ (signed < -5)),
            "overestimate_gt5": float(w @ (signed > 5)), "underestimate_any": float(w @ (signed < 0)),
            "overestimate_any": float(w @ (signed > 0)), "mean_signed_error": float(w @ signed)}


def wait_band(wait):
    return "00-15" if wait < 15 else "15-30" if wait < 30 else "30-60" if wait < 60 else "60+"


def summary(rows, predictions):
    y = np.array([r["target"]["remaining_wait_minutes"] for r in rows])
    if not len(rows):
        return {"counts": {"snapshots": 0, "encounters": 0, "sessions": 0}, "levels": {}}
    return {"counts": {"snapshots": len(rows), "encounters": len({r["metadata"]["encounter_id"] for r in rows}),
                       "sessions": len({r["metadata"]["session_id"] for r in rows})},
            "levels": {level: {model: metrics(y, pred, weights(rows, level)) for model, pred in predictions.items()}
                       for level in ("snapshot", "encounter", "session")}}


def grouped_summary(rows, predictions):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        meta = row["metadata"]
        for dimension in ("family", "department", "doctor_id", "prediction_kind"):
            groups[f"{dimension}/{meta[dimension]}"].append(i)
        groups[f"waiting_minutes/{wait_band(row['target']['remaining_wait_minutes'])}"].append(i)
        if any(tag in meta["tags"] for tag in ("missed_return", "priority")):
            groups["event_group/missed_or_priority"].append(i)
        for tag in meta["tags"]:
            groups[f"scenario_tag/{tag}"].append(i)
    return {group: summary([rows[i] for i in indices], {m: np.asarray(p)[indices] for m, p in predictions.items()})
            for group, indices in sorted(groups.items())}


def entity_results(rows, predictions, entity):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row["metadata"][entity]].append(i)
    for identifier, indices in sorted(groups.items()):
        yield {entity: identifier, **summary([rows[i] for i in indices], {m: np.asarray(p)[indices] for m, p in predictions.items()})}
