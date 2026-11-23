"""Post-lock correctness audit only; does not select/refit any model."""
import argparse
from collections import Counter
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from houanxin.engine import Simulation
from houanxin.features import snapshot as original_snapshot, FEATURE_NAMES as ORIGINAL
from houanxin.schemas import parse_time, stamp, canonical
from houanxin.phase2.dataset import load_rows,file_hash,write_json
from houanxin.phase4.cohort import scenario_for
from houanxin.phase4.features import snapshot,FEATURE_NAMES
from houanxin.phase4.dataset import audit
from houanxin.phase4.learning import checked_lock, load, predict, frame
from houanxin.phase4.evaluation import infer
import numpy as np
import lightgbm as lgb


def verify(root,name):
    root=Path(root); data=root/'data/phase4'/name; models=root/'models'/name; result=root/'results/phase4-study'/name
    manifest=json.loads((data/'split-manifest.json').read_text(encoding='utf-8'))
    records=manifest['sessions']; audited=audit(records)
    for filename,expected in manifest['files'].items():
        assert file_hash(data/filename)==expected,filename
    checked_lock(models,'model-lock.json'); checked_lock(models,'calibration-lock.json')
    result_manifest=json.loads((result/'result-manifest.json').read_text(encoding='utf-8'))
    for file,digest in result_manifest['files'].items():
        assert file_hash(result/file)==digest,file
    seed=manifest['plan']['seed']; checked=0; rows_count=0; encounter_split={}; counts=Counter(); intervals_checked=0
    for split in ('train','validation','calibration','test','unseen_doctor','unseen_clinic','shift'):
        sample=next(r for r in records if r['split']==split)
        # Decode index from saved session identifier; namespace/kind also explicit.
        index=int(sample['session_id'].split('-')[-1]); kind=sample['cohort']
        scenario,service_seed,record=scenario_for(index,seed,kind=kind,namespace=name,
                  min_patients=manifest['plan']['min_patients'],max_patients=manifest['plan']['max_patients'])
        sim=Simulation(scenario,service_seed); until=scenario.session.scheduled_start+timedelta(hours=14); sim.advance_to(until)
        events=list(sim.events)
        if record['missing_message']:
            candidates=[j for j,e in enumerate(events) if e.event_type=='SERVICE_COMPLETED']
            if candidates:
                j=candidates[len(candidates)//2]; events[j]=replace(events[j],recorded_at=stamp(until+timedelta(days=1)))
        saved=load_rows(data/'sessions'/sample['session_id']/'events.jsonl')
        assert [e.to_dict() for e in events]==saved,'Reproduction mismatch'
        checked += 1
        keys=set(); sampled=[]
        with (data/f'{split}.jsonl').open(encoding='utf-8') as stream:
            for line in stream:
                row=json.loads(line); m=row['metadata']; target=row['target']; f=row['features']
                key=(m['session_id'],m['encounter_id'],m['queue_episode'],m['prediction_at'])
                assert key not in keys,'Duplicate snapshot'; keys.add(key)
                assert encounter_split.setdefault(m['encounter_id'],split)==split,'Encounter contamination'
                assert set(f)==set(FEATURE_NAMES) and row['data_origin']=='synthetic'
                if row['eligible_for_training']:
                    wait=(parse_time(target['next_called_at'])-parse_time(m['prediction_at'])).total_seconds()/60
                    assert wait>=0 and abs(wait-target['remaining_wait_minutes'])<1e-9
                else:
                    assert target['remaining_wait_minutes'] is None
                if m['session_id']==sample['session_id'] and len(sampled)<5:
                    sampled.append(row)
                rows_count+=1; counts[(split,target['outcome_status'])]+=1
        for row in sampled:
            m=row['metadata']; asof=parse_time(m['prediction_at'])
            assert snapshot(saved,m['encounter_id'],asof)==row['features']
            original=original_snapshot(saved,m['encounter_id'],asof)['features']
            assert original=={k:row['features'][k] for k in ORIGINAL}
        if split in ('test','unseen_doctor','unseen_clinic','shift'):
            with (result/f'{split}-predictions.jsonl').open(encoding='utf-8') as stream:
                seen=set(); model_keys=None
                for line in stream:
                    p=json.loads(line); m=p['metadata']; key=(m['session_id'],m['encounter_id'],m['queue_episode'],m['prediction_at'])
                    assert key in keys and key not in seen; seen.add(key)
                    assert model_keys is None or set(p['predictions'])==model_keys
                    model_keys=set(p['predictions'])
                    assert all(np.isfinite(v) and v>=0 for v in p['predictions'].values())
                    assert 0<=p['lower']<=p['upper'] and np.isfinite(p['upper'])
                    intervals_checked+=1
                assert len(seen)==sum(r['eligible'] for r in records if r['split']==split)
    example=json.loads((models/'inference-example.json').read_text(encoding='utf-8'))
    saved=load(models/'lightgbm.joblib'); reloaded=load(models/'lightgbm.joblib')
    np.testing.assert_array_equal(predict(saved,[example['features']]),predict(reloaded,[example['features']]))
    native=lgb.Booster(model_file=str(models/'lightgbm.txt'))
    matrix=saved['preprocessor'].transform(frame([example['features']])).astype(np.float32)
    np.testing.assert_allclose(np.maximum(0,native.predict(matrix,num_threads=4)),predict(saved,[example['features']]),atol=1e-10,rtol=0)
    response=infer(models,example)
    report={'data_origin':'synthetic','split_audit':audited,'rows_checked':rows_count,
            'reproduced_sessions':checked,'fair_aligned_test_rows':intervals_checked,
            'feature_and_original16_parity_samples':35,'model_reload_and_native_parity':True,
            'all_data_model_result_hashes_match':True,'inference':response,
            'all_outcomes':{s:{k:v for (sp,k),v in counts.items() if sp==s} for s in sorted({s for s,k in counts})}}
    write_json(result/'acceptance.json',report)
    print(json.dumps({k:v for k,v in report.items() if k not in ('all_outcomes','inference')},ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--name',required=True); args=parser.parse_args()
    verify(Path(__file__).resolve().parents[1],args.name)
