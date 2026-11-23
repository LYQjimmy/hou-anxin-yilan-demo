"""Demo configurations wrapping Phase 1 presets, using the original fictitious catalog."""

from dataclasses import replace
from datetime import timedelta
from ..scenarios import preset
from ..schemas import Action, DoctorConfig, PatientPlan, Scenario, SessionConfig, parse_time

CATALOG = [
    dict(id="green-field", name="雲杉家庭診所", kind="基層診所", district="宜蘭市", department="家醫科", doctor="林醫師", address="宜蘭市城東生活圈", distanceKm=.8, mapX=31, mapY=44, serviceTags=["一般門診", "慢性病追蹤"], base=4.8, first_ticket=37, doctor_number=1),
    dict(id="peace-united", name="星禾聯合醫院", kind="地區醫院", district="羅東鎮", department="家醫科", doctor="陳醫師", address="羅東鎮北成生活圈", distanceKm=2.1, mapX=58, mapY=59, serviceTags=["整合門診", "無障礙服務"], base=5.9, first_ticket=53, doctor_number=11),
    dict(id="morning-light", name="月灣社區醫院", kind="區域醫院", district="冬山鄉", department="家醫科", doctor="王醫師", address="冬山鄉梅花生活圈", distanceKm=3.4, mapX=18, mapY=67, serviceTags=["社區照護", "成人健檢"], base=6.6, first_ticket=20, doctor_number=21),
    dict(id="clear-heart", name="青霧復健診所", kind="基層診所", district="礁溪鄉", department="骨科", doctor="蔡醫師", address="礁溪鄉溫泉生活圈", distanceKm=2.8, mapX=72, mapY=34, serviceTags=["骨科門診", "復健諮詢"], base=7.2, first_ticket=28, doctor_number=5),
    dict(id="north-star", name="晴芽兒科診所", kind="基層診所", district="五結鄉", department="小兒科", doctor="許醫師", address="五結鄉親河生活圈", distanceKm=4.1, mapX=82, mapY=50, serviceTags=["兒童門診", "友善候診"], base=6.1, first_ticket=42, doctor_number=3),
    dict(id="sunny-river", name="海棠耳鼻喉科", kind="基層診所", district="蘇澳鎮", department="耳鼻喉科", doctor="周醫師", address="蘇澳鎮港灣生活圈", distanceKm=5.2, mapX=76, mapY=74, serviceTags=["耳鼻喉門診", "預約優先"], base=4.2, first_ticket=64, doctor_number=4),
    dict(id="banqiao-care", name="稻光家庭診所", kind="基層診所", district="員山鄉", department="家醫科", doctor="黃醫師", address="員山鄉深溝生活圈", distanceKm=7.6, mapX=45, mapY=72, serviceTags=["家庭醫學", "高齡友善"], base=5.2, first_ticket=33, doctor_number=31),
    dict(id="lanyang-care", name="溪谷康健醫院", kind="區域醫院", district="壯圍鄉", department="骨科", doctor="吳醫師", address="壯圍鄉濱海生活圈", distanceKm=1.9, mapX=61, mapY=41, serviceTags=["骨科門診", "影像檢查"], base=7.7, first_ticket=47, doctor_number=15),
]


def public_catalog():
    return [{**{k: v for k, v in clinic.items() if k not in {"base", "first_ticket", "doctor_number"}},
             "region": "宜蘭縣", "data_origin": "synthetic"} for clinic in CATALOG]


def demo_scenario(clinic_id, name, slot_id, generation):
    clinic = next((c for c in CATALOG if c["id"] == clinic_id), None)
    if clinic is None:
        raise ValueError("Unknown synthetic clinic")
    original = preset(name)
    start = parse_time("2026-11-07T09:00:00+08:00")
    shift = start - original.session.scheduled_start
    doctors = (DoctorConfig(f"synthetic-doctor-{clinic['doctor_number']:02d}", clinic["base"], 3.5 if name == "C" else 1.2,
                            "lognormal" if name == "C" else "gamma", clinic["base"]),
               DoctorConfig(f"synthetic-doctor-{(clinic['doctor_number'] + 9) % 40 + 1:02d}", clinic["base"] * 1.15, 2, "gamma", clinic["base"] * 1.1))
    ids = {p.encounter_id: f"{slot_id}-p{i + 1:02d}" for i, p in enumerate(original.patients)}
    patients = []
    for i, p in enumerate(original.patients):
        # A has six checked-in patients and two awaiting manual check-in.
        arrived = start - timedelta(minutes=5) if name == "A" else p.arrived_at + shift
        checked = start - timedelta(minutes=4) if name == "A" and i < 6 else None if name == "A" else (p.check_in_at + shift if p.check_in_at else None)
        patients.append(replace(p, encounter_id=ids[p.encounter_id], ticket=clinic["first_ticket"] + i,
                                appointment_at=p.appointment_at + shift, arrived_at=arrived, check_in_at=checked))
    actions = []
    for a in original.actions:
        payload = dict(a.payload)
        if "encounter_ids" in payload:
            payload["encounter_ids"] = [ids[x] for x in payload["encounter_ids"]]
        actions.append(replace(a, at=a.at + shift, encounter_id=ids.get(a.encounter_id), payload=payload))
    session = replace(original.session, clinic_id=clinic_id, department=clinic["department"],
                      session_id=slot_id, scheduled_start=start,
                      actual_start=original.session.actual_start + shift, doctors=doctors, room_doctor_ids=(doctors[0].doctor_id,))
    return Scenario(f"phase3-scenario-{name}:generation:{generation}", session, tuple(patients), tuple(actions))


def deserialize_scenario(value):
    session = dict(value["session"])
    for name in ("scheduled_start", "actual_start"):
        session[name] = parse_time(session[name])
    session["doctors"] = tuple(DoctorConfig(**d) for d in session["doctors"])
    session["room_doctor_ids"] = tuple(session["room_doctor_ids"])
    session["event_delays"] = tuple(tuple(v) for v in session["event_delays"])
    patients = []
    for record in value["patients"]:
        p = dict(record)
        for name in ("appointment_at", "arrived_at", "check_in_at"):
            p[name] = parse_time(p[name]) if p[name] is not None else None
        patients.append(PatientPlan(**p))
    actions = [Action(parse_time(a["at"]), a["kind"], a["encounter_id"], a["payload"]) for a in value["actions"]]
    return Scenario(value["scenario_id"], SessionConfig(**session), tuple(patients), tuple(actions))
