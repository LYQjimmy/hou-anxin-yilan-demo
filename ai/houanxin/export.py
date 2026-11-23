"""Explicit local-only, non-overwriting exports. No network or database writes."""

from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
from typing import Any

from . import __version__
from .engine import Simulation
from .features import FEATURE_NAMES, generate_rows
from .schemas import canonical, stamp


def summary(simulation: Simulation, rows: list[dict[str, Any]]) -> dict[str, Any]:
    state, events = simulation.state, simulation.events
    return {"run_id": simulation.run_id, "scenario_id": simulation.scenario.scenario_id,
            "data_origin": "synthetic", "seed": simulation.seed,
            "event_count": len(events), "encounter_count": len(state["patients"]),
            "status_counts": dict(sorted(Counter(p["status"] for p in state["patients"].values()).items())),
            "call_count": sum(e.event_type == "CALLED" for e in events),
            "overdue_count": sum(e.event_type == "OVERDUE" for e in events),
            "recheck_in_count": sum(e.event_type == "RECHECKED_IN" for e in events),
            "training_rows": len(rows), "observed_rows": sum(r["target"]["outcome_observed"] for r in rows),
            "censored_rows": sum(not r["target"]["outcome_observed"] for r in rows),
            "simulated_until": stamp(simulation.now),
            "event_sha256": hashlib.sha256(canonical([e.to_dict() for e in events]).encode()).hexdigest()}


def export_run(simulation: Simulation, output_root: Path, interval_seconds: int = 60) -> tuple[Path, dict[str, Any]]:
    rows = generate_rows(simulation.events, simulation.now, interval_seconds)
    report = summary(simulation, rows)
    destination = output_root.resolve() / simulation.run_id
    # Refuse overwrite, even when the existing run was generated with the same seed.
    destination.mkdir(parents=True, exist_ok=False)
    contents = {
        "events.jsonl": "".join(canonical(e.to_dict()) + "\n" for e in simulation.events),
        "training_rows.jsonl": "".join(canonical(row) + "\n" for row in rows),
        "truth.jsonl": "".join(canonical({"run_id": simulation.run_id, "session_id": simulation.scenario.session.session_id,
                                           "data_origin": "synthetic", **p}) + "\n" for p in simulation.state["patients"].values()),
        "final_state.json": canonical(simulation.state) + "\n",
    }
    for filename, content in contents.items():
        with (destination / filename).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    manifest = {**report, "schema_version": "1.0", "generator_version": __version__,
                "python_version": platform.python_version(), "snapshot_interval_seconds": interval_seconds,
                "features": list(FEATURE_NAMES), "scenario": asdict(simulation.scenario),
                "runtime_actions": [asdict(a) for a in simulation.commands],
                "files": {name: hashlib.sha256(content.encode()).hexdigest() for name, content in contents.items()},
                "warning": "Synthetic-only; not clinical data or validated prediction performance."}
    with (destination / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(canonical(manifest) + "\n")
    return destination, report
