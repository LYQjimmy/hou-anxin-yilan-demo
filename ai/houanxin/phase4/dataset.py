"""Generate, seal and audit whole-session data; labels never enter feature code."""
from collections import Counter
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path

from ..engine import Simulation
from ..phase2.dataset import visible_snapshots, join_outcomes, trajectory_hash, write_json, file_hash, load_rows
from ..replay import empty_state, apply_event, ordered_events
from ..schemas import canonical, parse_time, stamp
from . import GENERATOR_VERSION, DISCLAIMER
from .cohort import scenario_for, split_for, ASSUMPTIONS
from .features import from_received_state, SERVICE_FEATURES, FEATURE_NAMES


def augmented_snapshots(events, until, interval_seconds):
    ordered = ordered_events(events)
    state, index = empty_state(), 0
    for row in visible_snapshots(ordered, until, interval_seconds):
        meta = row['metadata']
        while index < meta['known_event_sequence']:
            apply_event(state, ordered[index]); index += 1
        row['features'] = from_received_state(state, ordered[:index], meta['encounter_id'], parse_time(meta['prediction_at']))
        row['metadata']['known_event_types'] = sorted({e.event_type for e in ordered[:index]})
        row['schema_version'] = '4.0'
        yield row


def service_rows(events, until):
    """Features at actual service start, but ONLY if that prefix was received then.

    Active service duration is joined separately from later completion events.
    Delayed start receipts and unfinished outcomes are excluded and counted.
    """
    ordered = ordered_events(events)
    completed = {e.encounter_id:e for e in ordered if e.event_type == 'SERVICE_COMPLETED'}
    state, latest_receipt = empty_state(), parse_time(ordered[0].recorded_at)
    for i, event in enumerate(ordered):
        apply_event(state, event)
        latest_receipt = max(latest_receipt, parse_time(event.recorded_at))
        if event.event_type != 'SERVICE_STARTED':
            continue
        moment = parse_time(event.occurred_at)
        end = completed.get(event.encounter_id)
        if latest_receipt > moment or end is None or parse_time(end.recorded_at) > until:
            continue
        f = from_received_state(state, ordered[:i+1], event.encounter_id, moment)
        yield {'metadata': {'session_id': event.session_id, 'encounter_id':event.encounter_id,
                            'prediction_at': stamp(moment), 'known_event_sequence': i+1},
               'features': {k:f[k] for k in SERVICE_FEATURES},
               'target_service_minutes': end.event_payload['completions'][0]['active_service_minutes'],
               'target_observed_at': end.recorded_at, 'data_origin':'synthetic'}


def audit(records):
    for field in ('session_id', 'run_id', 'trajectory_hash', 'config_seed', 'service_seed'):
        values = [r[field] for r in records]
        if len(values) != len(set(values)):
            raise ValueError('Cross-split duplicate: '+field)
    for a,b in zip(('train','validation','calibration'), ('validation','calibration','test')):
        left, right = [r for r in records if r['split']==a], [r for r in records if r['split']==b]
        if not left or not right or max(r['date'] for r in left) >= min(r['date'] for r in right):
            raise ValueError('Dates overlap')
        if max(parse_time(r['observed_until']) for r in left) >= min(parse_time(r['first_event_at']) for r in right):
            raise ValueError('Outcome window overlaps next split')
    return {'unique_sessions_seeds_trajectories':True, 'chronological_disjoint_outcome_windows':True}


def generate(root, name, plan):
    root = Path(root)
    output = root/'data/phase4'/name
    output.mkdir(parents=True, exist_ok=False)
    write_json(output/'generator-config.json', {'version':GENERATOR_VERSION, 'plan':plan, 'assumptions':ASSUMPTIONS})
    splits = ('train','validation','calibration','test','unseen_doctor','unseen_clinic','shift')
    paths = {s:output/f'{s}.jsonl' for s in splits}
    handles = {s:p.open('x',encoding='utf-8',newline='\n') for s,p in paths.items()}
    services = {s:(output/f'{s}-service.jsonl').open('x',encoding='utf-8',newline='\n') for s in ('train','validation')}
    records, outcomes, counts = [], Counter(), Counter()
    (output/'sessions').mkdir()
    schedule = [('main',i,split_for(i,plan['counts'])) for i in range(sum(plan['counts'].values()))]
    schedule += [(kind,i,kind) for kind,n in plan['external_counts'].items() for i in range(n)]
    try:
        for order, (kind,i,split) in enumerate(schedule):
            scenario, seed, record = scenario_for(i, plan['seed'], kind=kind, namespace=name,
                                                   min_patients=plan['min_patients'], max_patients=plan['max_patients'])
            sim = Simulation(scenario,seed)
            until = scenario.session.scheduled_start+timedelta(hours=14)
            sim.advance_to(until)
            events = list(sim.events)
            # Receiver outage only alters receipt, never the actual engine trajectory.
            # Keep all real events for audit, but never bridge the missing prefix.
            if record['missing_message']:
                candidates = [j for j,e in enumerate(events) if e.event_type=='SERVICE_COMPLETED']
                if candidates:
                    j = candidates[len(candidates)//2]
                    events[j] = replace(events[j],recorded_at=stamp(until+timedelta(days=1)))
            folder = output/'sessions'/record['session_id']; folder.mkdir()
            with (folder/'events.jsonl').open('x',encoding='utf-8') as stream:
                for event in events:
                    stream.write(canonical(event)+'\n'); counts[event.event_type] += 1
            write_json(folder/'scenario.json',record)
            n, eligible, encounters = 0, 0, set()
            for row in join_outcomes(augmented_snapshots(events,until,plan['interval_seconds']),events,until):
                row['metadata'].update({k:record[k] for k in ('date','clinic_id','department','doctor_id','family','tags','cohort')})
                row['metadata']['split'] = split
                handles[split].write(canonical(row)+'\n')
                n += 1; eligible += row['eligible_for_training']; encounters.add(row['metadata']['encounter_id'])
                outcomes[(split,row['target']['outcome_status'])] += 1
            service_count = 0
            if split in services:
                for row in service_rows(events,until):
                    services[split].write(canonical(row)+'\n'); service_count += 1
            record = {k:v for k,v in record.items() if k!='scenario'}
            record.update(split=split, run_id=sim.run_id, trajectory_hash=trajectory_hash(events),
                          first_event_at=events[0].occurred_at, observed_until=stamp(until),
                          rows=n, eligible=eligible, sampled_encounters=len(encounters), service_rows=service_count,
                          events_sha256=file_hash(folder/'events.jsonl'), scenario_sha256=file_hash(folder/'scenario.json'))
            records.append(record)
            if (order+1)%10==0:
                print(f'Generated {order+1}/{len(schedule)} sessions; {sum(r["rows"] for r in records)} snapshots',flush=True)
    finally:
        for handle in [*handles.values(),*services.values()]:
            handle.close()
    checked = audit(records)
    # Explicitly reject any collision with historical Phase 2 seeds or trajectories.
    prior = json.loads((root/'data/phase2/phase2-study-20261107/split-manifest.json').read_text(encoding='utf-8'))
    for key in ('session_id','run_id','trajectory_hash','config_seed','service_seed'):
        if {r[key] for r in records} & {r[key] for r in prior['sessions']}:
            raise ValueError('Phase 2 overlap: '+key)
    manifest = {'data_origin':'synthetic','generator_version':GENERATOR_VERSION,'disclaimer':DISCLAIMER,
                'sessions':records,'plan':plan,'split_audit':checked,'phase2_overlap':False,'event_counts':dict(counts),
                'outcomes':{s:{k:n for (sp,k),n in outcomes.items() if sp==s} for s in splits},
                'files':{p.name:file_hash(p) for p in output.glob('*.json*')},'feature_names':FEATURE_NAMES}
    write_json(output/'split-manifest.json',manifest)
    # Seal is created BEFORE any fitting. Training reads train/validation only.
    write_json(output/'holdout-seal.json',{'plan_sha256':file_hash(output/'generator-config.json'),
               'manifest_sha256':file_hash(output/'split-manifest.json'),
               'holdouts':{s:file_hash(paths[s]) for s in splits if s not in ('train','validation')},
               'policy':'Calibration only after model lock; final holdouts once after calibration lock.'})
    return manifest


def read_partition(root, name, split, *, stage):
    allowed = {'train':{'train','validation'}, 'calibrate':{'calibration'},
               'evaluate':{'test','unseen_doctor','unseen_clinic','shift'}}
    if split not in allowed.get(stage,set()):
        raise ValueError('Forbidden partition access for stage')
    output = Path(root)/'data/phase4'/name
    seal = json.loads((output/'holdout-seal.json').read_text(encoding='utf-8'))
    if file_hash(output/'split-manifest.json') != seal['manifest_sha256']:
        raise ValueError('Manifest changed after seal')
    manifest = json.loads((output/'split-manifest.json').read_text(encoding='utf-8'))
    path = output/f'{split}.jsonl'
    if file_hash(path) != manifest['files'][path.name]:
        raise ValueError('Sealed data modified')
    return [r for r in load_rows(path) if r['eligible_for_training']]
