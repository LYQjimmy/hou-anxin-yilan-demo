"""One-time held-out evaluation, paired session bootstrap and model diagnostics."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import time

import numpy as np
from ..features import FEATURE_NAMES as ORIGINAL
from ..phase2.dataset import write_json, file_hash, load_rows
from ..replay import replay, ordered_events
from ..schemas import parse_time, stamp
from ..phase2.learning import load_bundle, predict_bundle
from ..phase2.evaluation import weights, summary, grouped_summary, entity_results, metrics
from .features import FEATURE_NAMES, known_queue_wait
from .learning import load, predict, hybrid, checked_lock, frame
from .dataset import read_partition
from .calibration import bounds, interval_metrics

MODEL_LABELS = {'phase2_lgbm':'Phase 2 LightGBM','phase2_rf':'Phase 2 隨機森林','phase4_lgbm':'Phase 4 LightGBM',
                'phase4_hybrid':'Phase 4 混合模型','rules':'原始規則', 'phase4_asymmetric':'非對稱損失',
                'phase4_original16':'新資料／原 16 特徵','queue_rule_v2':'新隊列規則 v2'}


def paired_bootstrap(rows, before, after, *, seed=20261108, repetitions=1000):
    """Resample sessions; retain all encounters and snapshots with their weights."""
    y = np.array([r['target']['remaining_wait_minutes'] for r in rows])
    counts, groups = defaultdict(int), defaultdict(list)
    for i,r in enumerate(rows):
        m=r['metadata']; counts[(m['session_id'],m['encounter_id'])]+=1; groups[m['session_id']].append(i)
    vector = {'mae_improvement':np.abs(before-y)-np.abs(after-y),
              'hit3_improvement':(np.abs(after-y)<=3).astype(float)-(np.abs(before-y)<=3),
              'under5_reduction':(before-y < -5).astype(float)-(after-y < -5)}
    denominator = np.array([len({rows[i]['metadata']['encounter_id'] for i in ix}) for ix in groups.values()])
    rng = np.random.default_rng(seed)
    choices = rng.integers(0,len(groups),size=(repetitions,len(groups)))
    result = {}
    for name,v in vector.items():
        numerator = np.array([sum(v[i]/counts[(rows[i]['metadata']['session_id'],rows[i]['metadata']['encounter_id'])] for i in ix) for ix in groups.values()])
        samples = numerator[choices].sum(axis=1)/denominator[choices].sum(axis=1)
        result[name] = {'estimate':float(numerator.sum()/denominator.sum()),
                        'ci95':np.quantile(samples,[.025,.975]).tolist()}
    return {'cluster':'session','repetitions':repetitions,'sessions':len(groups),'metrics':result,
            'caveat':'Conditional on fixed models and this synthetic generator; not training-seed or clinical uncertainty.'}


def explanation(bundle,rows,output,seed):
    """Use model-native TreeSHAP; one seeded snapshot per encounter, <=1000."""
    groups = defaultdict(list)
    for i,r in enumerate(rows):
        groups[r['metadata']['encounter_id']].append(i)
    rng = np.random.default_rng(seed)
    chosen = [int(rng.choice(indices)) for indices in groups.values()]
    if len(chosen)>1000:
        chosen = sorted(rng.choice(chosen,1000,replace=False).tolist())
    selected = [rows[i] for i in chosen]
    pre = bundle['preprocessor']
    x = pre.transform(frame([r['features'] for r in selected])).astype(np.float32)
    contrib = bundle['model'].predict(x,pred_contrib=True,num_threads=4)
    raw = bundle['model'].predict(x,num_threads=4)
    np.testing.assert_allclose(contrib.sum(axis=1),raw,rtol=1e-8,atol=1e-8)
    names = pre.get_feature_names_out()
    aggregate = np.zeros((len(selected),len(FEATURE_NAMES)))
    for j,name in enumerate(names):
        for k,feature in enumerate(FEATURE_NAMES):
            if name in (f'num__{feature}',f'num__missingindicator_{feature}') or name.startswith(f'cat__{feature}_'):
                aggregate[:,k] += contrib[:,j]; break
    means = dict(sorted(zip(FEATURE_NAMES,np.abs(aggregate).mean(axis=0).tolist()),key=lambda x:-x[1]))
    records = [r['features'] for r in rows]
    y = np.array([r['target']['remaining_wait_minutes'] for r in rows]); w = weights(rows)
    base = predict(bundle,records)
    # ID perturbations diagnose model dependence without selecting another model.
    changed = [dict(f,doctor_id='unseen-diagnostic') for f in records]
    unknown = predict(bundle,changed)
    delayed = [dict(f,data_age_minutes=f['data_age_minutes']+5) for f in records]
    delayed_prediction = predict(bundle,delayed)
    # Recompute actual delayed received-prefix features for first snapshot/encounter.
    # This isolated perturbation above is NOT an operational delay experiment.
    cases = np.argsort(np.abs(raw-np.array([r['target']['remaining_wait_minutes'] for r in selected])))[-10:][::-1]
    details = []
    for i in cases:
        contributions = sorted(zip(FEATURE_NAMES,aggregate[i].tolist()),key=lambda x:-abs(x[1]))[:8]
        details.append({'metadata':selected[i]['metadata'],'actual':selected[i]['target']['remaining_wait_minutes'],
                        'prediction':float(max(0,raw[i])),'contributions':dict(contributions),'base_value':float(contrib[i,-1])})
    result = {'method':'LightGBM native TreeSHAP, tree-path dependent, raw un-clipped output',
              'samples':len(selected),'one_snapshot_per_encounter':True,'additivity_checked':True,
              'mean_absolute_shap_minutes':means,'clinic_id_in_features':False,
              'original_mae':metrics(y,base,w)['mae'],'unknown_doctor_mae':metrics(y,unknown,w)['mae'],
              'unknown_doctor_mean_abs_prediction_change':float(w@np.abs(base-unknown)),
              'age_only_plus5_mean_abs_prediction_change':float(w@np.abs(base-delayed_prediction)),
              'age_only_is_not_causal_or_full_receipt_delay':True,'large_error_examples':details,
              'warning':'SHAP describes model contributions, not causes. Correlated columns can share importance.'}
    write_json(Path(output)/'shap-analysis.json',result)
    return result


def receipt_delay_analysis(bundle,rows,data_folder,output,seed=20261108):
    """Paired receiver-only +5 min delay, same clock/label; no hidden state repair."""
    from .features import from_received_state
    groups=defaultdict(list)
    for r in rows:
        groups[r['metadata']['encounter_id']].append(r)
    rng=np.random.default_rng(seed)
    candidates=[items[int(rng.integers(len(items)))] for items in groups.values()]
    chosen=sorted(rng.choice(len(candidates),min(200,len(candidates)),replace=False).tolist())
    cached={}; original=[]; delayed=[]; truths=[]; unavailable=0
    for index in chosen:
        row=candidates[index]; m=row['metadata']; sid=m['session_id']; now=parse_time(m['prediction_at'])
        if sid not in cached:
            raw=ordered_events(load_rows(Path(data_folder)/'sessions'/sid/'events.jsonl'))
            cached[sid]=[replace(e,recorded_at=stamp(parse_time(e.recorded_at)+timedelta(minutes=5))) for e in raw]
        events=cached[sid]; state=replay(events,as_of=now,knowledge=True)
        patient=state['patients'].get(m['encounter_id'])
        if patient is None or patient['status']!='waiting' or patient['episode']!=m['queue_episode']:
            unavailable+=1; continue
        f=from_received_state(state,events[:state['last_sequence']],m['encounter_id'],now)
        original.append(row['features']); delayed.append(f); truths.append(row['target']['remaining_wait_minutes'])
    result={'design':'One seeded random eligible snapshot per encounter, sample <=200; all receipts delayed by 5 min; same actual events, clock and call label.',
            'attempted':len(chosen),'unavailable_or_episode_mismatch':unavailable,'paired_available':len(truths),
            'warning':'Research sensitivity only. Phase 3 stale-data rejection is unchanged. Availability loss cannot be treated as zero error.'}
    if truths:
        a,b=predict(bundle,original),predict(bundle,delayed)
        result.update(original=metrics(truths,a),delayed=metrics(truths,b),mean_abs_prediction_change=float(np.mean(np.abs(a-b))))
    write_json(Path(output)/'receipt-delay-analysis.json',result)
    return result


def evaluate(root,name,result):
    root,result = Path(root),Path(result)
    # Reject repetition BEFORE reading any final holdout.
    result.mkdir(parents=True,exist_ok=False)
    folder = root/'models'/name
    model_lock = checked_lock(folder,'model-lock.json')
    checked_lock(folder,'calibration-lock.json')
    if model_lock['data_seal_sha256'] != file_hash(root/'data/phase4'/name/'holdout-seal.json'):
        raise ValueError('Data seal changed')
    write_json(result/'evaluation-lock.json',{'model_lock_sha256':file_hash(folder/'model-lock.json'),
               'calibration_lock_sha256':file_hash(folder/'calibration-lock.json'),'test_used_for_selection':False})
    models = {'phase4_lgbm':load(folder/'lightgbm.joblib'),'phase4_asymmetric':load(folder/'quadquad_065.joblib'),
              'phase4_original16':load(folder/'l1_original16.joblib')}
    service = load(folder/'hybrid-service.joblib')
    low_model,high_model=load(folder/'quantile-0.05.joblib'),load(folder/'quantile-0.95.joblib')
    original_dir = root/'models/phase2-study-20261107'
    old = {'phase2_lgbm':load_bundle(original_dir/'lightgbm.joblib'),'phase2_rf':load_bundle(original_dir/'random_forest.joblib')}
    calibration = json.loads((folder/'calibration.json').read_text(encoding='utf-8'))
    all_metrics, timing, intervals, ci = {}, {}, {}, {}
    for split in ('test','unseen_doctor','unseen_clinic','shift'):
        rows = read_partition(root,name,split,stage='evaluate')
        records=[r['features'] for r in rows]; projected=[{k:f[k] for k in ORIGINAL} for f in records]
        predictions={}; timing[split]={}
        for key,bundle in old.items():
            t=time.perf_counter(); predictions[key]=predict_bundle(bundle,projected); timing[split][key]=time.perf_counter()-t
        for key,bundle in models.items():
            t=time.perf_counter(); predictions[key]=predict(bundle,projected if key=='phase4_original16' else records); timing[split][key]=time.perf_counter()-t
        t=time.perf_counter(); predictions['phase4_hybrid']=hybrid(service,records); timing[split]['phase4_hybrid']=time.perf_counter()-t
        predictions['rules']=np.array([r['baseline']['expected'] for r in rows])
        predictions['queue_rule_v2']=np.array([known_queue_wait(f,.68*(f['recent_service_mean_minutes'] or f['historical_service_mean_minutes'])+.32*f['historical_service_mean_minutes']) for f in records])
        for pred in predictions.values():
            if len(pred)!=len(rows) or not np.isfinite(pred).all() or (pred<0).any():
                raise AssertionError('Non-fair or invalid prediction coverage')
        low,high=bounds(predict(low_model,records),predict(high_model,records))
        calibrated=bounds(low,high,calibration['adjustment_minutes'])
        intervals[split]={'uncalibrated':interval_metrics(rows,low,high),'calibrated':interval_metrics(rows,*calibrated)}
        subgroup={}
        for family in sorted({r['metadata']['family'] for r in rows}):
            ix=[i for i,r in enumerate(rows) if r['metadata']['family']==family]
            subgroup[family]=interval_metrics([rows[i] for i in ix],calibrated[0][ix],calibrated[1][ix])
        intervals[split]['by_family']=subgroup
        all_metrics[split]={'overall':summary(rows,predictions),'groups':grouped_summary(rows,predictions)}
        for kind in ('DOCTOR_PAUSED','DOCTOR_RESUMED','DELAY_ANNOUNCED','OVERDUE','RECHECKED_IN','PRIORITY_INSERTED','MASS_CHECK_IN_COMPLETED'):
            ix=[i for i,r in enumerate(rows) if kind in r['metadata'].get('known_event_types',[])]
            if ix:
                all_metrics[split]['groups']['observed_event/'+kind]=summary([rows[i] for i in ix],{m:p[ix] for m,p in predictions.items()})
        for entity in ('session_id','encounter_id'):
            with (result/f'{split}-{entity}.jsonl').open('x',encoding='utf-8') as out:
                for item in entity_results(rows,predictions,entity):
                    out.write(json.dumps(item,ensure_ascii=False,allow_nan=False)+'\n')
        ci[split]={key:paired_bootstrap(rows,predictions['phase2_lgbm'],predictions[key]) for key in ('phase4_lgbm','phase4_hybrid')}
        # All predictions share this exact, ordered snapshot key set and true labels.
        with (result/f'{split}-predictions.jsonl').open('x',encoding='utf-8') as out:
            for i,r in enumerate(rows):
                out.write(json.dumps({'metadata':r['metadata'],'actual':r['target']['remaining_wait_minutes'],
                           'predictions':{m:float(v[i]) for m,v in predictions.items()},
                           'lower':float(calibrated[0][i]),'upper':float(calibrated[1][i]),'data_origin':'synthetic'},ensure_ascii=False,allow_nan=False)+'\n')
        if split=='test':
            explanation(models['phase4_lgbm'],rows,result,20261108)
            receipt_delay_analysis(models['phase4_lgbm'],rows,root/'data/phase4'/name,result)
        print(f"{split}: {len(rows)} held-out snapshots, Phase 4 MAE {all_metrics[split]['overall']['levels']['encounter']['phase4_lgbm']['mae']:.4f}",flush=True)
    write_json(result/'metrics.json',all_metrics)
    write_json(result/'intervals.json',intervals)
    write_json(result/'cluster-bootstrap.json',ci)
    write_json(result/'performance.json',timing)
    example=json.loads((folder/'inference-example.json').read_text(encoding='utf-8'))
    response=infer(folder,example)
    write_json(result/'inference-test.json',response)
    write_json(result/'result-manifest.json',{'model_name':name,'all_models_same_rows':True,
               'files':{p.name:file_hash(p) for p in result.iterdir() if p.is_file()}})
    return all_metrics


def infer(folder,request):
    from ..schemas import parse_time
    from datetime import datetime, timezone
    if set(request) != {'features','prediction_at'}:
        raise ValueError('Only features and an aware prediction_at required')
    parse_time(request['prediction_at'])
    folder=Path(folder)
    checked_lock(folder,'model-lock.json'); checked_lock(folder,'calibration-lock.json')
    model=load(folder/'lightgbm.joblib')
    features=[request['features']]
    calibration=json.loads((folder/'calibration.json').read_text(encoding='utf-8'))
    low,high=bounds(predict(load(folder/'quantile-0.05.joblib'),features),predict(load(folder/'quantile-0.95.joblib'),features),calibration['adjustment_minutes'])
    return {'predicted_minutes':float(predict(model,features)[0]),'lower_minutes':float(low[0]),'upper_minutes':float(high[0]),
            'prediction_at':request['prediction_at'],'generated_at':datetime.now(timezone.utc).isoformat(),
            'model_version':model['model_version'],'target_coverage':.9,'calibration_unit':'session maximum',
            'data_origin':'synthetic','status':'research_only','distribution_shift_guarantee':False}
