"""Small, fictitious outpatient scenarios, not empirical hospital distributions."""

from datetime import datetime, timedelta

from .schemas import Action, DoctorConfig, PatientPlan, Scenario, SessionConfig


def preset(name: str) -> Scenario:
    name = name.upper()
    if name not in {"A", "B", "C"}:
        raise ValueError("Scenario must be A, B or C")
    start = datetime.fromisoformat("2026-11-06T09:00:00+08:00")
    at = lambda minutes: start + timedelta(minutes=minutes)
    doctor = DoctorConfig("synthetic-doctor-1", 5.0, 1.2 if name != "C" else 3.5,
                          "gamma" if name != "C" else "lognormal", 5.0)
    backup = DoctorConfig("synthetic-doctor-2", 6.0, 2.0, "gamma", 6.0)
    session = SessionConfig("synthetic-yilan-001", "家醫科", f"session-{name}-20261106-am", "morning",
                            start, at(12 if name == "B" else 0), (doctor, backup), (doctor.doctor_id,),
                            event_delays=(("CHECKED_IN", 30.0),) if name == "C" else ())
    patients = []
    for index in range(8):
        arrival = -5 if name in {"B", "C"} else -5 + index * 2
        patients.append(PatientPlan(f"synthetic-{name}-{index + 1:03}", index + 1, at(index * 5),
                                    at(arrival), None if name == "C" else at(arrival + 0.5),
                                    miss_first_call=name == "C" and index == 0,
                                    recheck_delay_minutes=3.0 if name == "C" and index == 0 else None))
    actions = []
    if name == "B":
        actions = [Action(at(-5), "delay", payload={"minutes": 12}),
                   Action(at(18), "pause"), Action(at(28), "resume")]
    if name == "C":
        actions = [Action(at(-4), "mass_check_in", payload={"encounter_ids": [p.encounter_id for p in patients]}),
                   Action(at(-1), "priority", patients[6].encounter_id),
                   Action(at(-2), "cancel", patients[7].encounter_id),
                   Action(at(5), "pause"), Action(at(9), "resume")]
    return Scenario(f"scenario-{name}", session, tuple(patients), tuple(actions))
