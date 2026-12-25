from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import joblib
import lightgbm as lgb

from houanxin.engine import Simulation
from houanxin.features import snapshot as original_snapshot, FEATURE_NAMES as ORIGINAL
from houanxin.scenarios import preset
from houanxin.schemas import parse_time, canonical
from houanxin.phase2.dataset import join_outcomes, file_hash, write_json
from houanxin.phase4.features import snapshot, FEATURE_NAMES, SERVICE_FEATURES, from_received_state, known_queue_wait
from houanxin.phase4.dataset import augmented_snapshots, service_rows, audit, read_partition
from houanxin.phase4.cohort import scenario_for, split_for
from houanxin.phase4.learning import frame, preprocessor, fit, make_bundle, load, predict, quadquad, candidate_plan, checked_lock
from houanxin.phase4.calibration import bounds, session_quantile
from houanxin.phase4.evaluation import paired_bootstrap, evaluate


class Phase4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim=Simulation(preset('C'),42); cls.sim.run()
        cls.rows=list(join_outcomes(augmented_snapshots(cls.sim.events,cls.sim.now,180),cls.sim.events,cls.sim.now))
        cls.example=next(r for r in cls.rows if r['eligible_for_training'])

    def test_01_original16_parity(self):
        for row in self.rows[::8]:
            m=row['metadata']; old=original_snapshot(self.sim.events,m['encounter_id'],parse_time(m['prediction_at']))
            self.assertEqual({k:row['features'][k] for k in ORIGINAL},old['features'])

    def test_02_no_future_prefix_dependency(self):
        row=self.example; m=row['metadata']; now=parse_time(m['prediction_at'])
        self.assertEqual(snapshot(self.sim.events,m['encounter_id'],now),snapshot(self.sim.events[:m['known_event_sequence']],m['encounter_id'],now))

    def test_03_received_timestamps(self):
        for row in self.rows:
            m=row['metadata']; now=parse_time(m['prediction_at'])
            self.assertTrue(all(parse_time(e.recorded_at)<=now and parse_time(e.occurred_at)<=now for e in self.sim.events[:m['known_event_sequence']]))

    def test_04_future_feature_rejected(self):
        f=dict(self.example['features'],next_called_at='future')
        with self.assertRaises(ValueError): frame([f])

    def test_05_missing_feature_rejected(self):
        f=dict(self.example['features']); del f['effective_ahead']
        with self.assertRaises(ValueError): frame([f])

    def test_06_numeric_contract(self):
        for value in (-1,float('inf'),'10'):
            with self.assertRaises(ValueError): frame([dict(self.example['features'],effective_ahead=value)])
        self.assertEqual(frame([dict(self.example['features'],service_mean_minus_history=-2)]).iloc[0]['service_mean_minus_history'],-2)

    def test_07_missing_unknown_categories(self):
        f=self.example['features']; pre=preprocessor(); pre.fit(frame([f]*3))
        other=dict(f,service_mean_10=None,doctor_id='unseen')
        self.assertTrue(np.isfinite(pre.transform(frame([other]))).all())

    def test_08_extra_feature_count(self):
        self.assertEqual(len(FEATURE_NAMES),38)
        self.assertEqual(set(self.example['features']),set(FEATURE_NAMES))

    def test_09_service_label_separate(self):
        for r in service_rows(self.sim.events,self.sim.now):
            self.assertEqual(set(r['features']),set(SERVICE_FEATURES))
            self.assertGreater(parse_time(r['target_observed_at']),parse_time(r['metadata']['prediction_at']))
            self.assertNotIn('target_service_minutes',r['features'])

    def test_10_reproducible_scenarios(self):
        for kind in ('main','unseen_doctor','unseen_clinic','shift'):
            a,seed,_=scenario_for(2,800,kind=kind,min_patients=5,max_patients=8)
            b,other,_=scenario_for(2,800,kind=kind,min_patients=5,max_patients=8)
            one,two=Simulation(a,seed),Simulation(b,other); one.run(); two.run()
            self.assertEqual(canonical(one.events),canonical(two.events))

    def test_11_seeds_are_split_isolated(self):
        items=[scenario_for(i,800,kind=k,min_patients=5,max_patients=8)[2] for k in ('main','unseen_doctor','unseen_clinic','shift') for i in (0,10)]
        for key in ('session_id','config_seed','service_seed'):
            self.assertEqual(len({r[key] for r in items}),len(items))

    def test_12_chronological_split(self):
        counts=dict(train=180,validation=60,calibration=60,test=60)
        self.assertEqual([split_for(i,counts) for i in (179,180,239,240,299,300,359)],['train','validation','validation','calibration','calibration','test','test'])
        with self.assertRaises(ValueError): split_for(360,counts)

    def test_13_forbidden_holdout_access(self):
        for split in ('test','calibration','shift'):
            with self.assertRaises(ValueError): read_partition('.', 'absent',split,stage='train')

    def test_14_no_test_calibration_overlap(self):
        records=[]
        for i,part in enumerate(('train','validation','calibration','test')):
            records.append(dict(session_id=str(i),run_id=str(i),trajectory_hash=str(i),config_seed=i,service_seed=i,
                                split=part,date=f'2027-01-{i+1:02d}',observed_until=f'2027-01-{i+1:02d}T12:00:00+08:00',first_event_at=f'2027-01-{i+1:02d}T09:00:00+08:00'))
        self.assertTrue(audit(records)['unique_sessions_seeds_trajectories'])
        records[-1]['session_id']=records[-2]['session_id']
        with self.assertRaises(ValueError): audit(records)

    def test_15_interval_order_and_nonnegative(self):
        lo,hi=bounds([8,-3],[2,4],2)
        np.testing.assert_array_equal(lo,[0,0]); np.testing.assert_array_equal(hi,[10,6])
        with self.assertRaises(ValueError): bounds([1],[float('inf')])

    def test_16_session_calibration_not_snapshot_count(self):
        ids=[str(i) for i in range(10)]; y=np.arange(10,dtype=float)
        a=session_quantile(y,np.zeros(10),np.zeros(10),ids)
        b=session_quantile(np.repeat(y,3),np.zeros(30),np.zeros(30),np.repeat(ids,3))
        self.assertEqual(a,b); self.assertEqual(a['adjustment_minutes'],9.)

    def test_17_insufficient_calibration_rejected(self):
        with self.assertRaises(ValueError): session_quantile(np.ones(2),np.zeros(2),np.zeros(2),['a','b'])

    def test_18_queue_uses_effective_order_only(self):
        f=dict(self.example['features'],effective_ahead=3,occupied_rooms=1,current_service_elapsed_minutes=2,session_opened=True,known_paused=False)
        self.assertEqual(known_queue_wait(f,5),18)
        self.assertEqual(known_queue_wait(dict(f,effective_ahead=0),5),3)

    def test_19_no_hidden_truth_dependency(self):
        from inspect import getsource
        import houanxin.phase4.features as feature_module
        source=getsource(feature_module)
        self.assertNotIn('._jobs',source); self.assertNotIn('._heap',source)
        self.assertNotIn('miss_first_call',source); self.assertNotIn('recheck_delay_minutes',source)

    def test_20_quadquad_gradient_and_weight(self):
        class Dataset:
            def get_label(self): return np.array([10.,10.])
            def get_weight(self): return np.array([2.,2.])
        grad,hess=quadquad(np.array([9.,11.]),Dataset())
        np.testing.assert_allclose(grad,[-5.2,2.8]); np.testing.assert_allclose(hess,[5.2,2.8])

    def test_21_equal_encounter_cluster_bootstrap(self):
        rows=[]
        for s in ('a','b','c'):
            for e,n in (('one',1),('two',10)):
                rows += [{'metadata':{'session_id':s,'encounter_id':s+e},'target':{'remaining_wait_minutes':10}}]*n
        a=paired_bootstrap(rows,np.full(len(rows),12.),np.full(len(rows),11.),repetitions=50)
        self.assertAlmostEqual(a['metrics']['mae_improvement']['estimate'],1.,places=12)
        np.testing.assert_allclose(a['metrics']['mae_improvement']['ci95'],[1.,1.])

    def test_22_repeated_evaluation_stops_before_read(self):
        with tempfile.TemporaryDirectory() as d:
            with patch('houanxin.phase4.evaluation.read_partition',side_effect=AssertionError('Holdout read')):
                with self.assertRaises(FileExistsError): evaluate('.', 'absent',d)

    def test_23_load_failure_is_isolated(self):
        from houanxin.phase2.learning import load_bundle,predict_bundle
        root=Path(__file__).resolve().parents[1]
        original=load_bundle(root/'models/phase2-study-20261107/lightgbm.joblib')
        f={k:self.example['features'][k] for k in ORIGINAL}
        before=predict_bundle(original,[f])
        with self.assertRaises(FileNotFoundError): load(root/'models/phase4-missing.joblib')
        np.testing.assert_array_equal(before,predict_bundle(original,[f]))

    def test_24_save_reload_and_training_reproducible(self):
        records=[dict(self.example['features'],effective_ahead=i%10) for i in range(80)]
        pre=preprocessor(); x=pre.fit_transform(frame(records)).astype(np.float32)
        y=np.array([3.*(i%10) for i in range(80)]); w=np.ones(80)/80
        config=candidate_plan(True)[0]['params']
        one,_=fit(x,y,x,y,w,w,config,52,True); two,_=fit(x,y,x,y,w,w,config,52,True)
        np.testing.assert_allclose(one.predict(x,num_threads=4),two.predict(x,num_threads=4),rtol=0,atol=1e-12)
        bundle=make_bundle(one,pre,FEATURE_NAMES,'test','unit')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'model.joblib'; joblib.dump(bundle,path)
            predictions=predict(load(path),records)
            np.testing.assert_array_equal(predictions,predict(bundle,records))
            self.assertTrue(np.isfinite(predictions).all() and (predictions>=0).all())

    def test_25_missing_outcomes_not_zero(self):
        incomplete=[r for r in self.rows if not r['eligible_for_training']]
        self.assertTrue(incomplete)
        self.assertTrue(all(r['target']['remaining_wait_minutes'] is None for r in incomplete))

    def test_26_lock_tampering_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d); (path/'value').write_text('one')
            write_json(path/'lock.json',{'files':{'value':file_hash(path/'value')}})
            checked_lock(path,'lock.json'); (path/'value').write_text('two')
            with self.assertRaises(ValueError): checked_lock(path,'lock.json')

    def test_27_preprocessor_fit_only_train(self):
        training=[dict(self.example['features'],service_mean_10=v) for v in (1.,3.,5.)]
        pre=preprocessor(); pre.fit(frame(training))
        before=deepcopy(pre.named_transformers_['num'].statistics_)
        pre.transform(frame([dict(self.example['features'],service_mean_10=99999,doctor_id='unknown')]))
        np.testing.assert_array_equal(before,pre.named_transformers_['num'].statistics_)

    def test_28_current_features_survive_future_changes(self):
        row=self.rows[len(self.rows)//3]; m=row['metadata']; now=parse_time(m['prediction_at'])
        later=[e for e in self.sim.events if parse_time(e.occurred_at)>now]
        altered=[replace(e,event_payload={}) if e in later else e for e in self.sim.events]
        self.assertEqual(snapshot(self.sim.events,m['encounter_id'],now),snapshot(altered,m['encounter_id'],now))

    def test_29_phase4_failure_cannot_break_phase3_api(self):
        from fastapi.testclient import TestClient
        from houanxin.phase3.app import create_app
        from houanxin.phase3.config import Settings
        with tempfile.TemporaryDirectory() as d, patch('houanxin.phase4.learning.load',side_effect=RuntimeError('broken phase4 artifact')) as failing:
            app=create_app(Settings(data_dir=Path(d),seed_defaults=True,background_clock=False))
            with TestClient(app,base_url='http://127.0.0.1:8765',client=('127.0.0.1',50000)) as client:
                health=client.get('/api/health')
                self.assertEqual(health.status_code,200)
                self.assertEqual(health.json()['models']['lightgbm']['status'],'loaded')
                self.assertEqual(len(client.get('/api/clinics').json()['clinics']),8)
                failing.assert_not_called()


if __name__=='__main__': unittest.main()
