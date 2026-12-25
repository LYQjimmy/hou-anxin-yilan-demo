"""Scenario configuration factory. All truth is produced by Phase 1 Simulation."""

from dataclasses import asdict
from datetime import datetime, timedelta
import hashlib
import random

from ..schemas import Action, DoctorConfig, PatientPlan, Scenario, SessionConfig, parse_time
from . import GENERATOR_VERSION

DEPARTMENTS = ("家醫科", "內科", "小兒科", "耳鼻喉科", "骨科", "皮膚科", "眼科", "復健科", "神經內科", "泌尿科")
MEANS = (5.0, 7.0, 6.0, 4.0, 8.0, 4.5, 5.5, 6.5, 10.0, 7.5)
ASSUMPTIONS = {
    "data_origin": "synthetic", "generator_version": GENERATOR_VERSION,
    "note": "以下全部是研究情境假設，並非實際醫院統計。",
    "clinics": 8, "departments": list(DEPARTMENTS), "doctors": 40, "rooms_per_session": 1,
    "patients_per_session": [20, 60], "sessions_per_date": 10,
    "scenario_probabilities": {"normal": .35, "unstable": .20, "delay": .20, "complex": .25},
    "service": {"department_means_minutes": list(MEANS), "doctor_multiplier_uniform": [.80, 1.20],
                "session_speed_multiplier_uniform": [.85, 1.15], "historical_prior_noise_uniform": [.88, 1.12],
                "normal_cv_uniform": [.20, .45], "unstable_cv_uniform": [.65, 1.05],
                "complex_cv_uniform": [.45, .85], "distribution": "gamma; unstable/complex have 0.5 lognormal probability"},
    "arrivals": {"appointment_spacing": "0.65 * doctor mean minutes", "arrival_jitter_minutes_uniform": [-20, 8],
                 "check_in_delay_minutes_uniform": [0, 3], "walk_in_probability": .12, "no_show_probability": .04},
    "delay_family": {"late_open_minutes_uniform": [5, 25], "pause_at_minutes_uniform": [35, 65],
                     "pause_duration_minutes_uniform": [5, 18], "announcement_noise_minutes_uniform": [-4, 4]},
    "complex_family": {"miss_first_call_probability_per_patient": .12, "recheck_after_minutes_uniform": [3, 18],
                       "priority_probability_per_patient": .08, "mass_arrival_probability": .55,
                       "mass_arrival_fraction": .35},
    "non_normal_extras": {"early_close_probability": .08, "close_after_minutes_uniform": [65, 110],
                          "transmission_delay_probability": .25, "check_in_delay_seconds_uniform": [10, 60],
                          "completion_delay_seconds_uniform": [5, 40], "cancel_probability_per_patient": .025,
                          "departure_probability_per_patient": .015},
    "ood": {"new_doctor_ids": True, "service_speed_multiplier": 1.30, "cv_multiplier": 1.40,
            "late_and_pause_duration_multiplier": 1.75, "receipt_delay_multiplier": 3.0,
            "family_probabilities": {"unstable": .25, "delay": .35, "complex": .40}},
}


def seed_for(master: int, namespace: str, index: int, role: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{GENERATOR_VERSION}:{master}:{namespace}:{index}:{role}".encode()).digest()[:8], "big")


def build_scenario(index: int, master: int, *, ood: bool = False, min_patients: int = 20,
                   max_patients: int = 60, namespace: str = "main"):
    if index < 0 or not 2 <= min_patients <= max_patients:
        raise ValueError("Invalid cohort size/index")
    namespace = namespace + ("-ood" if ood else "-iid")
    config_seed = seed_for(master, namespace, index, "configuration")
    service_seed = seed_for(master, namespace, index, "service")
    rng = random.Random(config_seed)
    roster = random.Random(seed_for(master, "roster", index * 17 % 40, "doctor"))
    doctor_index = index * 17 % 40
    dept = doctor_index % 10
    doctor_id = f"{'ood' if ood else 'synthetic'}-doctor-{doctor_index + 1:02d}"
    clinic = f"synthetic-clinic-{doctor_index % 8 + 1:02d}"
    day = datetime.fromisoformat("2026-06-01T09:00:00+08:00" if ood else "2026-01-01T09:00:00+08:00")
    afternoon = rng.randrange(2)
    start = day + timedelta(days=index // 10, hours=5 * afternoon)
    session_id = f"{namespace}-{master}-{index:05d}"
    family = rng.choices(["unstable", "delay", "complex"], [.25, .35, .40])[0] if ood else rng.choices(
        ["normal", "unstable", "delay", "complex"], [.35, .20, .20, .25])[0]
    latent_doctor_mean = MEANS[dept] * roster.uniform(.8, 1.2)
    # Historical information is an imperfect independent prior, not this session's truth.
    historical = latent_doctor_mean * roster.uniform(.88, 1.12)
    mean = latent_doctor_mean * rng.uniform(.85, 1.15) * (1.3 if ood else 1)
    cv = rng.uniform(*({"unstable": (.65, 1.05), "complex": (.45, .85)}.get(family, (.20, .45))))
    cv *= 1.4 if ood else 1
    distribution = "lognormal" if family in {"unstable", "complex"} and rng.random() < .5 else "gamma"
    doctor = DoctorConfig(doctor_id, mean, mean * cv, distribution, historical)
    late = rng.uniform(5, 25) * (1.75 if ood else 1) if family == "delay" else 0
    actions = []
    tags = [family]
    if late:
        actions.append(Action(start - timedelta(minutes=3), "delay", payload={"minutes": max(0, late + rng.uniform(-4, 4))}))
        pause_at = start + timedelta(minutes=late + rng.uniform(35, 65))
        actions += [Action(pause_at, "pause"), Action(pause_at + timedelta(minutes=rng.uniform(5, 18) * (1.75 if ood else 1)), "resume")]
        tags.extend(["late_open", "pause"])
    transmission = family != "normal" and rng.random() < .25
    delays = (("CHECKED_IN", rng.uniform(10, 60) * (3 if ood else 1)),
              ("SERVICE_COMPLETED", rng.uniform(5, 40) * (3 if ood else 1))) if transmission else ()
    if transmission:
        tags.append("transmission_delay")
    early_close = family != "normal" and rng.random() < .08
    if early_close:
        actions.append(Action(start + timedelta(minutes=rng.uniform(65, 110)), "close"))
        tags.append("early_close")
    count = rng.randint(min_patients, max_patients)
    mass = family == "complex" and rng.random() < .55
    mass_ids = []
    patients = []
    for i in range(count):
        encounter = f"{session_id}-p{i + 1:03d}"
        appointment = start + timedelta(minutes=i * latent_doctor_mean * .65)
        arrival = max(start - timedelta(minutes=25), appointment + timedelta(minutes=rng.uniform(-20, 8)))
        check_in = arrival + timedelta(minutes=rng.uniform(0, 3))
        registration = "walk_in" if rng.random() < .12 else "appointment"
        missed = family == "complex" and rng.random() < .12
        recheck = rng.uniform(3, 18) if missed else None
        draw = rng.random()
        terminal = ("cancel" if draw < .025 else "depart" if draw < .04 else None) if family != "normal" else None
        priority = family == "complex" and rng.random() < .08
        no_show = rng.random() < .04
        in_mass = mass and i < max(2, int(count * .35))
        if terminal:
            arrival, check_in = start - timedelta(minutes=12), start - timedelta(minutes=10)
            actions.append(Action(start - timedelta(minutes=5), terminal, encounter))
        elif priority:
            arrival, check_in = start - timedelta(minutes=7), start - timedelta(minutes=6)
            actions.append(Action(start - timedelta(minutes=1), "priority", encounter))
            tags.append("priority")
        elif in_mass:
            arrival, check_in = start - timedelta(minutes=4), None
            mass_ids.append(encounter)
        elif no_show:
            arrival, check_in, registration = None, None, "appointment"
            missed = False
        if missed:
            tags.append("missed_return")
        patients.append(PatientPlan(encounter, i + 1, appointment, arrival, check_in, registration,
                                    miss_first_call=missed, recheck_delay_minutes=recheck))
    if mass_ids:
        actions.append(Action(start - timedelta(minutes=3), "mass_check_in", payload={"encounter_ids": mass_ids}))
        tags.append("mass_arrival")
    session = SessionConfig(clinic, DEPARTMENTS[dept], session_id, "afternoon" if afternoon else "morning",
                            start, start + timedelta(minutes=late), (doctor,), (doctor_id,), event_delays=delays)
    scenario = Scenario(f"phase2-{'ood-' if ood else ''}{family}", session, tuple(patients), tuple(actions))
    metadata = {"session_id": session_id, "date": start.date().isoformat(), "family": family,
                "clinic_id": clinic, "department": DEPARTMENTS[dept], "doctor_id": doctor_id,
                "config_seed": config_seed, "service_seed": service_seed, "tags": sorted(set(tags)),
                "patient_count": count, "scenario": asdict(scenario)}
    return scenario, service_seed, metadata


def chronological_split(records):
    dates = sorted({r["date"] for r in records})
    if len(dates) < 5:
        raise ValueError("At least five independent dates required")
    a, b = max(1, int(len(dates) * .6)), max(2, int(len(dates) * .8))
    mapping = {day: "train" if i < a else "validation" if i < b else "test" for i, day in enumerate(dates)}
    return {r["session_id"]: mapping[r["date"]] for r in records}


def audit_splits(records):
    for key in ("session_id", "run_id", "trajectory_hash", "config_seed", "service_seed"):
        seen = {}
        for record in records:
            value = record[key]
            if value in seen:
                raise ValueError(f"Duplicate trajectory/session/seed: {key}")
            seen[value] = record["split"]
    by_split = {name: {r["date"] for r in records if r["split"] == name} for name in ("train", "validation", "test")}
    if not all(by_split.values()) or not max(by_split["train"]) < min(by_split["validation"]) or not max(by_split["validation"]) < min(by_split["test"]):
        raise ValueError("Non-chronological/date-overlapping splits")
    if all("observed_until" in r and "first_event_at" in r for r in records):
        for earlier, later in (("train", "validation"), ("validation", "test")):
            end = max(parse_time(r["observed_until"]) for r in records if r["split"] == earlier)
            beginning = min(parse_time(r["first_event_at"]) for r in records if r["split"] == later)
            if end >= beginning:
                raise ValueError("Outcome observation extends into next split's prediction window")
    return {name: {"dates": sorted(days), "sessions": sum(r["split"] == name for r in records)} for name, days in by_split.items()}
