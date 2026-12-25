import argparse
import json
import time
from pathlib import Path
from . import DISCLAIMER, GENERATOR_VERSION
from .learning import candidate_plan, train
from .dataset import generate
from .calibration import calibrate
from .evaluation import evaluate, infer
from ..phase2.dataset import write_json, file_hash


def main():
    started=time.perf_counter()
    parser=argparse.ArgumentParser(description=DISCLAIMER)
    parser.add_argument('action',choices=['prepare','train','calibrate','evaluate','report','predict'])
    parser.add_argument('--name',required=True)
    parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    if not args.name.startswith('phase4-') or not all(c.isalnum() or c=='-' for c in args.name):
        parser.error('Safe Phase 4 experiment name required')
    root=Path(__file__).resolve().parents[2]
    research=root/'results/phase4-study'
    prereg=research/(args.name+'-preregister.json')
    if args.action=='prepare':
        if not (research/'diagnosis/report.md').is_file():
            raise ValueError('Complete historical diagnosis first')
        plan={'name':args.name,'generator_version':GENERATOR_VERSION,'seed':2026110801 if args.smoke else 2026110802,
              'counts':dict(train=10,validation=10,calibration=10,test=10) if args.smoke else dict(train=180,validation=60,calibration=60,test=60),
              'external_counts':dict(unseen_doctor=10,unseen_clinic=10,shift=10) if args.smoke else dict(unseen_doctor=40,unseen_clinic=40,shift=40),
              'min_patients':5 if args.smoke else 20,'max_patients':8 if args.smoke else 60,'interval_seconds':180,
              'smoke':args.smoke,'candidates':candidate_plan(args.smoke),'threads':4,'target_coverage':.9,
              'selection':'Minimum validation encounter-weighted MAE among expanded symmetric candidates; asymmetric and 16-feature ablation are separate comparisons.',
              'interval_method':'0.05/0.95 quantile models + nonnegative session-max CQR, ceil((n+1)*.9) order statistic',
              'bootstrap':{'cluster':'session','repetitions':1000,'seed':20261108},
              'diagnosis_sha256':file_hash(research/'diagnosis/report.md'),
              'sources':{p.name:file_hash(p) for p in Path(__file__).parent.glob('*.py')}}
        write_json(prereg,plan)
        print(generate(root,args.name,plan)['split_audit'])
    elif args.action=='predict':
        print(json.dumps(infer(root/'models'/args.name,json.loads((root/'models'/args.name/'inference-example.json').read_text(encoding='utf-8'))),ensure_ascii=False,indent=2))
    else:
        plan=json.loads(prereg.read_text(encoding='utf-8'))
        if args.action=='train':
            for file in ('features.py','cohort.py','dataset.py','learning.py','calibration.py'):
                if file_hash(Path(__file__).parent/file)!=plan['sources'][file]:
                    raise ValueError('Preregistered source changed: '+file)
            print(train(root,args.name,plan)['name'])
        elif args.action=='calibrate':
            print(calibrate(root,args.name)['adjustment_minutes'])
        elif args.action=='evaluate':
            evaluate(root,args.name,research/args.name)
        else:
            from .reporting import report
            report(root,args.name)
    if args.action in {'prepare','train','calibrate','evaluate'}:
        from ..phase2.experiment import peak_memory_mib
        write_json(research/(args.name+'-'+args.action+'-runtime.json'),
                   {'elapsed_seconds':time.perf_counter()-started,'peak_working_set_mib':peak_memory_mib(),'cpu_threads':4})


if __name__=='__main__':
    main()
