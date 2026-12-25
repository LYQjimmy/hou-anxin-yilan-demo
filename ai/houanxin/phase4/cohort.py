"""Versioned settings for the ORIGINAL simulator, never a second truth engine."""
from dataclasses import asdict, replace
from datetime import datetime, timedelta
import random

from ..phase2.cohort import build_scenario, seed_for, ASSUMPTIONS as PHASE2_ASSUMPTIONS
from ..schemas import Scenario, Action
from . import GENERATOR_VERSION

ASSUMPTIONS = {
    'data_origin': 'synthetic', 'note': '全部為研究假設，不是醫院統計。',
    'base_factory': 'Phase 2 build_scenario with new namespace and seeds', 'base': PHASE2_ASSUMPTIONS,
    'session_speed_multiplier': [.8, 1.35], 'additional_cv_multiplier': [1., 1.3],
    'delayed_event_receipt_seconds': [20, 180],
    'missing_message_probability_per_session': .06, 'missing_message': 'one middle event received after observation horizon; never repaired from truth',
    'priority_timing': 'half of configured priority patients check in and gain priority 20–90 min after scheduled start, unless early closure configured',
    'future_pause_probability_non_delay': .12, 'future_pause_duration_minutes': [5, 20],
    'shift': {'mean_multiplier': 1.5, 'cv_multiplier': 1.5, 'pause_duration_multiplier': 2., 'receipt_multiplier': 2.},
    'unseen_doctor': 'new IDs and independently sampled roster, same service ranges',
    'unseen_clinic': 'new IDs, otherwise same ranges; clinic ID is not a feature',
    'rooms': 1, 'cutoff_hours': 14,
}


def scenario_for(index, master, *, kind='main', namespace='phase4-study', min_patients=20, max_patients=60):
    if kind not in {'main', 'unseen_doctor', 'unseen_clinic', 'shift'}:
        raise ValueError('Unknown cohort')
    namespace = f'{namespace}-{GENERATOR_VERSION}-{kind}'
    # Namespace isolates configuration and service seeds from every Phase 2 run.
    scenario, service_seed, meta = build_scenario(index, master, namespace=namespace,
                                                 min_patients=min_patients, max_patients=max_patients)
    rng = random.Random(seed_for(master, namespace, index, 'phase4-extension'))
    origin = datetime.fromisoformat({'main':'2027-01-01T09:00:00+08:00', 'unseen_doctor':'2027-06-01T09:00:00+08:00',
                                     'unseen_clinic':'2027-07-01T09:00:00+08:00', 'shift':'2027-08-01T09:00:00+08:00'}[kind])
    start = origin + timedelta(days=index//10, hours=5*(scenario.session.period == 'afternoon'))
    delta = start - scenario.session.scheduled_start
    doctors = []
    for d in scenario.session.doctors:
        factor = rng.uniform(.8, 1.35) * (1.5 if kind == 'shift' else 1.)
        mean = d.mean_minutes*factor
        prior = d.historical_mean_minutes
        if kind == 'unseen_doctor':
            roster = random.Random(seed_for(master, namespace, index*17 % 40, 'unseen-roster'))
            change = roster.uniform(.8, 1.2)
            mean *= change; prior *= change
        identifier = d.doctor_id.replace('synthetic', 'phase4-unseen') if kind == 'unseen_doctor' else d.doctor_id
        doctors.append(replace(d, doctor_id=identifier, mean_minutes=mean,
                               std_minutes=mean*(d.std_minutes/d.mean_minutes)*rng.uniform(1, 1.3)*(1.5 if kind == 'shift' else 1),
                               historical_mean_minutes=prior))
    patients = [replace(p, appointment_at=p.appointment_at+delta,
                        arrived_at=p.arrived_at+delta if p.arrived_at else None,
                        check_in_at=p.check_in_at+delta if p.check_in_at else None) for p in scenario.patients]
    actions = [replace(a, at=a.at+delta) for a in scenario.actions]
    tags = list(meta['tags'])
    if 'early_close' not in tags:
        for i, action in enumerate(actions):
            if action.kind == 'priority' and rng.random() < .5:
                when = start + timedelta(minutes=rng.uniform(20, 90))
                j = next(j for j, p in enumerate(patients) if p.encounter_id == action.encounter_id)
                # Same-time check-in is scheduled before the action, dispatch comes last.
                patients[j] = replace(patients[j], arrived_at=when, check_in_at=when)
                actions[i] = replace(action, at=when)
                tags.append('mid_session_priority')
    if meta['family'] != 'delay' and rng.random() < .12:
        when = start+timedelta(minutes=rng.uniform(35, 75))
        actions += [Action(when, 'pause'), Action(when+timedelta(minutes=rng.uniform(5,20)*(2 if kind=='shift' else 1)), 'resume')]
        tags.append('pause')
    if kind == 'shift':
        for i, a in enumerate(actions):
            if a.kind == 'resume':
                pause = max((p.at for p in actions if p.kind == 'pause' and p.at < a.at), default=a.at)
                actions[i] = replace(a, at=a.at+(a.at-pause))
    delays = tuple((k, rng.uniform(20,180)*(2 if kind=='shift' else 1)) for k, _ in scenario.session.event_delays)
    clinic = meta['clinic_id'].replace('synthetic', 'phase4-unseen') if kind == 'unseen_clinic' else meta['clinic_id']
    session = replace(scenario.session, scheduled_start=start, actual_start=scenario.session.actual_start+delta,
                      doctors=tuple(doctors), room_doctor_ids=(doctors[0].doctor_id,), clinic_id=clinic, event_delays=delays)
    result = Scenario('phase4-'+kind+'-'+meta['family'], session, tuple(patients), tuple(actions))
    missing = rng.random() < .06
    if missing:
        tags.append('missing_message')
    meta.update(date=start.date().isoformat(), clinic_id=clinic, doctor_id=doctors[0].doctor_id,
                tags=sorted(set(tags)), scenario=asdict(result), cohort=kind, missing_message=missing)
    return result, service_seed, meta


def split_for(index, counts):
    if any(v < 10 or v % 10 for v in counts.values()):
        raise ValueError('Each chronological split uses complete dates (multiples of 10)')
    for name in ('train', 'validation', 'calibration', 'test'):
        if index < counts[name]:
            return name
        index -= counts[name]
    raise ValueError('Index outside split plan')
