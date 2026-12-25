"""Session-block CQR: calibrate one maximum score per independent session."""
from collections import defaultdict
import math
import json
from pathlib import Path
import numpy as np

from ..phase2.dataset import write_json, file_hash
from ..phase2.evaluation import weights
from .dataset import read_partition
from .learning import checked_lock, load, predict


def bounds(low,high,adjustment=0.):
    low,high = np.asarray(low,dtype=float),np.asarray(high,dtype=float)
    if low.shape != high.shape or not np.isfinite(low).all() or not np.isfinite(high).all() or not math.isfinite(adjustment) or adjustment < 0:
        raise ValueError('Invalid interval')
    return np.maximum(0,np.minimum(low,high)-adjustment), np.maximum(0,np.maximum(low,high)+adjustment)


def session_quantile(y,low,high,sessions,coverage=.9):
    if not 0 < coverage < 1 or not len(y) or not len(y)==len(low)==len(high)==len(sessions):
        raise ValueError('Invalid calibration input')
    low,high = bounds(low,high)
    if not np.isfinite(y).all() or (np.asarray(y)<0).any():
        raise ValueError('Invalid label')
    groups = defaultdict(list)
    for s,score in zip(sessions,np.maximum.reduce([low-y,y-high,np.zeros(len(y))])):
        groups[s].append(float(score))
    scores = sorted(max(values) for values in groups.values())
    k = math.ceil((len(scores)+1)*coverage)
    if k > len(scores):
        raise ValueError('Not enough independent calibration sessions for finite bound')
    return {'target_coverage':coverage,'unit':'entire session maximum over eligible snapshots',
            'calibration_sessions':len(scores),'rank':k,'adjustment_minutes':scores[k-1],
            'session_scores':{s:max(v) for s,v in groups.items()},
            'warning':'Session exchangeability is required for nominal validity. Temporal/field shift has no coverage guarantee.'}


def interval_metrics(rows,low,high):
    y = np.array([r['target']['remaining_wait_minutes'] for r in rows])
    included = (y>=low)&(y<=high)
    groups = defaultdict(list)
    for i,r in enumerate(rows):
        groups[r['metadata']['session_id']].append(i)
    return {'encounter_weighted_coverage':float(weights(rows)@included),
            'session_weighted_point_coverage':float(weights(rows,'session')@included),
            'whole_session_coverage':float(np.mean([included[index].all() for index in groups.values()])),
            'mean_width_minutes':float(weights(rows)@(high-low)),
            'sessions':len(groups),'snapshots':len(rows)}


def calibrate(root,name):
    folder = Path(root)/'models'/name
    checked_lock(folder,'model-lock.json')
    if (folder/'calibration.json').exists():
        raise FileExistsError('Calibration already fixed')
    rows = read_partition(root,name,'calibration',stage='calibrate')
    features = [r['features'] for r in rows]
    low,high = bounds(predict(load(folder/'quantile-0.05.joblib'),features),predict(load(folder/'quantile-0.95.joblib'),features))
    y = np.array([r['target']['remaining_wait_minutes'] for r in rows])
    calibration = session_quantile(y,low,high,[r['metadata']['session_id'] for r in rows])
    calibration['before'] = interval_metrics(rows,low,high)
    calibration['after'] = interval_metrics(rows,*bounds(low,high,calibration['adjustment_minutes']))
    calibration['calibration_metrics_are_not_test_metrics'] = True
    write_json(folder/'calibration.json',calibration)
    write_json(folder/'calibration-lock.json',{'files':{p:file_hash(folder/p) for p in ('model-lock.json','calibration.json')},
               'data_sha256':file_hash(Path(root)/'data/phase4'/name/'calibration.jsonl')})
    return calibration
