"""Bounded CPU experiments with train-only processing and explicit lock files."""
import math
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import lightgbm as lgb
import joblib
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder

from ..features import FEATURE_NAMES as ORIGINAL
from ..phase2.dataset import write_json, file_hash, load_rows
from ..phase2.evaluation import weights, metrics
from ..phase2.learning import versions, clean_predictions
from .features import FEATURE_NAMES, CATEGORICAL, SIGNED, SERVICE_FEATURES, known_queue_wait
from .dataset import read_partition
from . import VERSION, GENERATOR_VERSION


def frame(records, names=FEATURE_NAMES):
    clean = []
    for record in records:
        if set(record) != set(names):
            raise ValueError('Exact feature contract required; metadata and labels forbidden')
        row = {}
        for k in names:
            v = record[k]
            if k in CATEGORICAL:
                if v is not None and not isinstance(v,str):
                    raise ValueError('Invalid categorical feature')
                row[k] = v or '__MISSING__'
            elif v is None or isinstance(v,(float,np.floating)) and math.isnan(v):
                row[k] = np.nan
            else:
                if not isinstance(v,(int,float,bool,np.number)) or not math.isfinite(v) or (v < 0 and k not in SIGNED):
                    raise ValueError('Invalid numeric feature: '+k)
                if k in {'known_paused','session_opened'} and v not in (0,1):
                    raise ValueError('Invalid flag')
                row[k] = float(v)
        clean.append(row)
    return pd.DataFrame(clean,columns=names)


def preprocessor(names=FEATURE_NAMES, drop_doctor=False):
    numeric = [k for k in names if k not in CATEGORICAL]
    categories = [k for k in names if k in CATEGORICAL and not (drop_doctor and k=='doctor_id')]
    return ColumnTransformer([
        ('num', SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),numeric),
        ('cat', OneHotEncoder(handle_unknown='ignore',sparse_output=False,dtype=np.float32),categories)
    ], sparse_threshold=0)


def quadquad(prediction, dataset):
    """Shin et al. Eq.4: epsilon=y-p, alpha=.65, including sample weights."""
    difference = prediction-dataset.get_label()
    coefficient = np.where(difference < 0, .65, .35)
    w = dataset.get_weight()
    w = np.ones(len(difference)) if w is None else w
    return 4*coefficient*difference*w, 4*coefficient*w


def candidate_plan(smoke=False):
    small = dict(num_leaves=15,max_depth=6,min_data_in_leaf=8 if smoke else 80,
                 lambda_l1=1.,lambda_l2=10.,learning_rate=.04)
    large = dict(num_leaves=31,max_depth=8,min_data_in_leaf=12 if smoke else 120,
                 lambda_l1=.5,lambda_l2=20.,learning_rate=.035)
    return [dict(name=n, objective=o, params=p, weighting=w, drop_doctor=d, original16=b) for n,o,p,w,d,b in (
        ('l1_small','regression_l1',small,'encounter',False,False),
        ('l1_regularized','regression_l1',large,'encounter',False,False),
        ('l2_small','regression',small,'encounter',False,False),
        ('l1_no_doctor','regression_l1',small,'encounter',True,False),
        ('l1_snapshot_weight','regression_l1',small,'snapshot',False,False),
        ('l1_original16','regression_l1',small,'encounter',False,True),
        ('quadquad_065','quadquad',small,'encounter',False,False),
    )]


def fit(x,y,xv,yv,wt,wv,config,seed,smoke, objective='regression_l1', alpha=None):
    params = {**config,'objective':quadquad if objective=='quadquad' else objective,
              'metric':'quantile' if objective=='quantile' else 'l1','verbosity':-1,'num_threads':4,
              'seed':seed,'device_type':'cpu','deterministic':True,'force_col_wise':True,'feature_fraction':.9}
    if alpha is not None:
        params['alpha'] = alpha
    dataset = lgb.Dataset(x,label=y,weight=wt*len(y),free_raw_data=True)
    validation = lgb.Dataset(xv,label=yv,weight=wv*len(yv),reference=dataset,free_raw_data=True)
    started = time.perf_counter()
    model = lgb.train(params,dataset,num_boost_round=70 if smoke else 500,valid_sets=[validation],
                      callbacks=[lgb.early_stopping(20 if smoke else 40,first_metric_only=True,verbose=False)])
    return model, time.perf_counter()-started


def make_bundle(model,pre,names,name,experiment):
    return {'model':model,'preprocessor':pre,'feature_names':tuple(names),'version':VERSION,
            'model_version':f'{VERSION}:{experiment}:{name}','data_origin':'synthetic',
            'generator_version':GENERATOR_VERSION,'versions':versions()}


def predict(bundle, records):
    x = bundle['preprocessor'].transform(frame(records,tuple(bundle['feature_names']))).astype(np.float32)
    return clean_predictions(bundle['model'].predict(x,num_threads=4))


def load(path):
    # Trusted local artifacts only; no uploaded pickle endpoint.
    bundle = joblib.load(Path(path))
    if bundle.get('version') != VERSION or bundle.get('data_origin') != 'synthetic' or tuple(bundle['feature_names']) not in (FEATURE_NAMES,ORIGINAL,SERVICE_FEATURES):
        raise ValueError('Unsupported Phase 4 model contract')
    for name in ('numpy','scikit-learn','lightgbm','joblib'):
        if bundle['versions'][name] != versions()[name]:
            raise ValueError('Saved runtime mismatch: '+name)
    return bundle


def checked_lock(folder, name):
    lock = json.loads((Path(folder)/name).read_text(encoding='utf-8'))
    for file, digest in lock['files'].items():
        if file_hash(Path(folder)/file) != digest:
            raise ValueError('Model lock changed: '+file)
    return lock


def train(root,name,plan):
    root = Path(root)
    folder = root/'models'/name
    folder.mkdir(parents=True,exist_ok=False)
    write_json(folder/'training-plan.json',plan)
    rows = read_partition(root,name,'train',stage='train')
    valid = read_partition(root,name,'validation',stage='train')
    if {r['metadata']['session_id'] for r in rows} & {r['metadata']['session_id'] for r in valid}:
        raise ValueError('Session leakage')
    y = np.array([r['target']['remaining_wait_minutes'] for r in rows]); yv = np.array([r['target']['remaining_wait_minutes'] for r in valid])
    wv = weights(valid)
    ledger, saved = [], {}
    best = None
    for config in plan['candidates']:
        names = ORIGINAL if config['original16'] else FEATURE_NAMES
        pre = preprocessor(names,config['drop_doctor'])
        records = [{k:r['features'][k] for k in names} for r in rows]
        records_v = [{k:r['features'][k] for k in names} for r in valid]
        x = pre.fit_transform(frame(records,names)).astype(np.float32)
        xv = pre.transform(frame(records_v,names)).astype(np.float32)
        model, elapsed = fit(x,y,xv,yv,weights(rows,config['weighting']),wv,config['params'],plan['seed'],plan['smoke'],config['objective'])
        pred = clean_predictions(model.predict(xv,num_threads=4))
        score = metrics(yv,pred,wv)
        record = {**config,'fit_seconds':elapsed,'iteration':model.best_iteration,'validation':score,
                  'train':metrics(y,clean_predictions(model.predict(x,num_threads=4)),weights(rows))}
        ledger.append(record)
        bundle = make_bundle(model,pre,names,config['name'],name)
        saved[config['name']] = bundle
        joblib.dump(bundle,folder/(config['name']+'.joblib'),compress=3)
        if not config['original16'] and config['objective'] != 'quadquad' and (best is None or score['mae'] < best['validation']['mae']):
            best = record
        print(f"{name}/{config['name']}: validation MAE {score['mae']:.4f}, fit {elapsed:.1f}s",flush=True)
    chosen = saved[best['name']]
    joblib.dump(chosen,folder/'lightgbm.joblib',compress=3)
    chosen['model'].save_model(str(folder/'lightgbm.txt'))
    # Fixed quantile settings, independent of the calibration outcomes.
    qpre = preprocessor()
    x = qpre.fit_transform(frame([r['features'] for r in rows])).astype(np.float32)
    xv = qpre.transform(frame([r['features'] for r in valid])).astype(np.float32)
    quantiles = []
    for alpha in (.05,.95):
        model, elapsed = fit(x,y,xv,yv,weights(rows),wv,plan['candidates'][0]['params'],plan['seed'],plan['smoke'],'quantile',alpha)
        bundle = make_bundle(model,qpre,FEATURE_NAMES,f'quantile-{alpha}',name)
        joblib.dump(bundle,folder/f'quantile-{alpha}.joblib',compress=3)
        quantiles.append({'alpha':alpha,'iteration':model.best_iteration,'fit_seconds':elapsed})
    # Service-time model has its own observed-only subset and later completion label.
    train_service = load_rows(root/'data/phase4'/name/'train-service.jsonl')
    valid_service = load_rows(root/'data/phase4'/name/'validation-service.jsonl')
    spre = preprocessor(SERVICE_FEATURES,drop_doctor=True)
    sx = spre.fit_transform(frame([r['features'] for r in train_service],SERVICE_FEATURES)).astype(np.float32)
    sv = spre.transform(frame([r['features'] for r in valid_service],SERVICE_FEATURES)).astype(np.float32)
    sy = np.array([r['target_service_minutes'] for r in train_service]); syv = np.array([r['target_service_minutes'] for r in valid_service])
    service, elapsed = fit(sx,sy,sv,syv,weights(train_service),weights(valid_service),plan['candidates'][0]['params'],plan['seed'],plan['smoke'],'regression')
    joblib.dump(make_bundle(service,spre,SERVICE_FEATURES,'hybrid-service',name),folder/'hybrid-service.joblib',compress=3)
    inference = valid[0]['features']
    before = predict(chosen,[inference]); after = predict(load(folder/'lightgbm.joblib'),[inference])
    np.testing.assert_allclose(before,after,rtol=0,atol=1e-12)
    write_json(folder/'inference-example.json',{'features':inference,'prediction_at':valid[0]['metadata']['prediction_at']})
    write_json(folder/'feature-contract.json',{'names':FEATURE_NAMES,'service_names':SERVICE_FEATURES,
               'selected_columns':chosen['preprocessor'].get_feature_names_out().tolist(),
               'categorical':CATEGORICAL,'allowed_signed':sorted(SIGNED),'fit_split':'train',
               'missing':'train numeric median + indicator; unknown categories all-zero',
               'truth':'minutes to next call in the same visible episode','future_data_allowed':False})
    write_json(folder/'selection.json',{'primary':best,'candidates':ledger,'quantile_models':quantiles,
               'service_model':{'rows':len(sy),'validation_rows':len(syv),'iteration':service.best_iteration,'fit_seconds':elapsed,
                                'validation_service_mae':metrics(syv,clean_predictions(service.predict(sv,num_threads=4)),weights(valid_service))},
               'calibration_used':False,'test_used':False,'versions':versions()})
    write_json(folder/'model-lock.json',{'data_seal_sha256':file_hash(root/'data/phase4'/name/'holdout-seal.json'),
               'files':{p.name:file_hash(p) for p in folder.iterdir() if p.is_file()}})
    return best


def hybrid(bundle,records):
    mus = predict(bundle,[{k:r[k] for k in SERVICE_FEATURES} for r in records])
    return clean_predictions([known_queue_wait(r,mu) for r,mu in zip(records,mus)])
