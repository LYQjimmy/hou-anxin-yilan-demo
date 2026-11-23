"""Incremental received-prefix replay; model inputs and outcome joins stay separate."""

from collections import Counter
from datetime import timedelta
import hashlib
import json
from pathlib import Path

from ..engine import Simulation
from ..features import FEATURE_NAMES, snapshot_from_state
from ..replay import apply_event, effective_queue, empty_state, ordered_events, validate_state
from ..schemas import canonical, parse_time, stamp, aware
from . import GENERATOR_VERSION
from .cohort import ASSUMPTIONS, audit_splits, build_scenario, chronological_split
from .rules import ADAPTER_VERSION, estimate, observed_inputs


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as file:
        file.write(canonical(value) + "\n")


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def trajectory_hash(events):
    """Ignore run/date/encounter aliases so a replay/rebased duplicate is rejected."""
    ordered = ordered_events(events)
    origin = parse_time(ordered[0].occurred_at)
    aliases = {ordered[0].session_id: "session", ordered[0].run_id: "run"}
    for event in ordered:
        if event.encounter_id and event.encounter_id not in aliases:
            aliases[event.encounter_id] = f"patient-{len(aliases)}"
    def normalized(value):
        if isinstance(value, str):
            if value in aliases:
                return aliases[value]
            if len(value) > 19 and value[4:5] == "-" and "T" in value:
                try:
                    return (parse_time(value) - origin).total_seconds()
                except ValueError:
                    pass
        if isinstance(value, list):
            return [normalized(v) for v in value]
        if isinstance(value, dict):
            return {k: normalized(v) for k, v in value.items()}
        return value
    contents = [(e.event_type, normalized(e.encounter_id), normalized(e.occurred_at),
                 normalized(e.recorded_at), normalized(e.event_payload)) for e in ordered]
    return hashlib.sha256(canonical(contents).encode()).hexdigest()


def visible_snapshots(events, observed_until, interval_seconds=180):
    """Grid updates plus first received waiting snapshot per queue episode.

    Receipt instants are examined to detect a newly visible episode. Repeated
    dynamic snapshots only use a fixed grid, independent of eventual outcomes.
    This yields the original sixteen features using the shared Phase 1 helper.
    """
    if not isinstance(interval_seconds, int) or interval_seconds <= 0:
        raise ValueError("Positive interval required")
    ordered = ordered_events(events)
    if not ordered:
        return
    cutoff = aware(observed_until)
    grid, moment = set(), parse_time(ordered[0].occurred_at)
    while moment <= cutoff:
        grid.add(moment)
        moment += timedelta(seconds=interval_seconds)
    receipts = {parse_time(e.recorded_at) for e in ordered if parse_time(e.recorded_at) <= cutoff}
    state, index = empty_state(), 0
    seen_episodes, seen_encounters = set(), set()
    counts = Counter()
    first = ordered[0]
    for moment in sorted(grid | receipts):
        while index < len(ordered):
            event = ordered[index]
            if parse_time(event.occurred_at) > moment or parse_time(event.recorded_at) > moment:
                break
            apply_event(state, event)
            validate_state(state)
            index += 1
        clinic = None
        for patient in effective_queue(state):
            encounter, episode = patient["encounter_id"], patient["episode"]
            episode_key = (encounter, episode)
            if moment not in grid and episode_key in seen_episodes:
                continue
            visible = snapshot_from_state(state, encounter, moment)
            if clinic is None:
                clinic = observed_inputs(state, visible["features"])
            counts[encounter] += 1
            yield {
                "schema_version": "1.0", "data_origin": "synthetic",
                "metadata": {"run_id": first.run_id, "scenario_id": first.scenario_id, "session_id": first.session_id,
                             "encounter_id": encounter, "queue_episode": episode, "prediction_at": stamp(moment),
                             "known_event_sequence": visible["known_event_sequence"], "status_at_prediction": visible["status"],
                             "observed_until": stamp(cutoff), "prediction_number": counts[encounter],
                             "prediction_kind": "dynamic" if encounter in seen_encounters else "first",
                             "episode_first_prediction": episode_key not in seen_episodes},
                "features": visible["features"],
                "baseline": {"expected": estimate(clinic, patient["ticket"])["expected"], "adapter_version": ADAPTER_VERSION},
            }
            seen_episodes.add(episode_key)
            seen_encounters.add(encounter)


def join_outcomes(snapshots, events, observed_until):
    """Labels never participate in snapshot selection or feature extraction."""
    calls, terminals = {}, {}
    cutoff = aware(observed_until)
    for event in ordered_events(events):
        if event.event_type == "CALLED":
            calls.setdefault((event.encounter_id, event.event_payload["patient"]["episode"]), event)
        elif event.event_type in {"CANCELLED", "DEPARTED", "WAITING_ENDED"}:
            terminals.setdefault(event.encounter_id, []).append(event)
    for row in snapshots:
        meta = row["metadata"]
        moment = parse_time(meta["prediction_at"])
        call = calls.get((meta["encounter_id"], meta["queue_episode"]))
        status, wait, called_at = "not_observed", None, None
        if call is not None and parse_time(call.recorded_at) <= cutoff:
            if parse_time(call.occurred_at) < moment:
                status = "already_called_before_snapshot"
            else:
                status, called_at = "observed", call.occurred_at
                wait = (parse_time(called_at) - moment).total_seconds() / 60
        else:
            terminal = next((e for e in terminals.get(meta["encounter_id"], [])
                             if moment <= parse_time(e.occurred_at) <= cutoff and parse_time(e.recorded_at) <= cutoff), None)
            if terminal:
                status = {"CANCELLED": "cancelled", "DEPARTED": "left", "WAITING_ENDED": "session_closed"}[terminal.event_type]
        observed = status == "observed"
        yield {**row, "target": {"next_called_at": called_at, "remaining_wait_minutes": wait,
                                "outcome_observed": observed, "outcome_status": status}, "eligible_for_training": observed}


def generate_dataset(output, *, master=20261107, sessions=300, ood_sessions=60,
                     min_patients=20, max_patients=60, interval_seconds=180, namespace="main"):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    settings = dict(master=master, sessions=sessions, ood_sessions=ood_sessions, min_patients=min_patients,
                    max_patients=max_patients, interval_seconds=interval_seconds, namespace=namespace)
    write_json(output / "generator-config.json", {"version": GENERATOR_VERSION, "settings": settings, "assumptions": ASSUMPTIONS,
                                                "sampling": "fixed grid + first visible waiting snapshot per episode"})
    prepared = [build_scenario(i, master, min_patients=min_patients, max_patients=max_patients, namespace=namespace)
                for i in range(sessions)]
    mapping = chronological_split([item[2] for item in prepared])
    prepared += [build_scenario(i, master, ood=True, min_patients=min_patients, max_patients=max_patients, namespace=namespace)
                 for i in range(ood_sessions)]
    paths = {s: output / f"{s}.jsonl" for s in ("train", "validation", "test", "ood")}
    handles = {s: p.open("x", encoding="utf-8", newline="\n") for s, p in paths.items()}
    manifests, counts, outcome_counts, event_counts = [], Counter(), Counter(), Counter()
    (output / "sessions").mkdir()
    try:
        for i, (scenario, service_seed, record) in enumerate(prepared):
            split = mapping.get(record["session_id"], "ood")
            simulation = Simulation(scenario, service_seed)
            simulation.run()
            events = simulation.events
            folder = output / "sessions" / record["session_id"]
            folder.mkdir()
            events_path = folder / "events.jsonl"
            with events_path.open("x", encoding="utf-8", newline="\n") as file:
                for event in events:
                    file.write(canonical(event) + "\n")
                    event_counts[event.event_type] += 1
            write_json(folder / "scenario.json", record)
            sampled, observed_encounters, sampled_encounters = 0, set(), set()
            rows = join_outcomes(visible_snapshots(events, simulation.now, interval_seconds), events, simulation.now)
            for row in rows:
                row["metadata"].update({k: record[k] for k in ("date", "clinic_id", "department", "doctor_id", "family", "tags")})
                row["metadata"]["split"] = split
                handles[split].write(canonical(row) + "\n")
                sampled += 1
                sampled_encounters.add(row["metadata"]["encounter_id"])
                outcome_counts[(split, row["target"]["outcome_status"])] += 1
                if row["eligible_for_training"]:
                    observed_encounters.add(row["metadata"]["encounter_id"])
            manifest = {k: v for k, v in record.items() if k != "scenario"}
            manifest.update(split=split, run_id=simulation.run_id, event_count=len(events),
                            first_event_at=events[0].occurred_at, observed_until=stamp(simulation.now),
                            trajectory_hash=trajectory_hash(events), events_sha256=file_hash(events_path),
                            scenario_sha256=file_hash(folder / "scenario.json"), rows=sampled,
                            sampled_encounters=len(sampled_encounters), observed_encounters=len(observed_encounters))
            manifests.append(manifest)
            counts[split] += sampled
            if (i + 1) % 10 == 0:
                print(f"generated {i + 1}/{len(prepared)} sessions; {sum(counts.values())} snapshots", flush=True)
    finally:
        for file in handles.values():
            file.close()
    audit = audit_splits(manifests)
    for path in paths.values():
        if not path.is_file():
            raise AssertionError("Missing split output")
    manifest = {"data_origin": "synthetic", "generator_version": GENERATOR_VERSION, "settings": settings,
                "feature_names": list(FEATURE_NAMES), "split_audit": audit, "sessions": manifests,
                "rows_by_split": dict(counts), "event_counts": dict(event_counts),
                "outcomes": {s: {status: n for (part, status), n in outcome_counts.items() if part == s} for s in paths},
                "files": {p.name: file_hash(p) for p in [*paths.values(), output / "generator-config.json"]}}
    write_json(output / "split-manifest.json", manifest)
    return manifest


def load_rows(path):
    with Path(path).open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]
