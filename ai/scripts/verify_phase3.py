"""Run small A/B/C acceptance scenarios through the API, without fitting any model."""

from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings
from houanxin.phase3.prediction import Predictor


def main():
    output = ROOT / 'results' / 'phase3-integration-20261107'
    output.mkdir(parents=True, exist_ok=True)
    predictor = Predictor(Settings().model_dir)
    report = {'data_origin': 'synthetic', 'note': '本實驗使用合成門診資料，尚未經真實醫療場域驗證。',
              'purpose': 'Phase 3 integration acceptance, not a held-out accuracy experiment',
              'model_status': predictor.status, 'scenarios': []}
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app(Settings(data_dir=Path(temporary), seed_defaults=False, background_clock=False), predictor)
        with TestClient(app, base_url='http://127.0.0.1:8765', client=('127.0.0.1', 55000)) as client:
            service = app.state.service
            headers = {'Authorization': 'Bearer ' + service.auth.credentials['simulation'], 'X-HouAnxin-Client': 'houanxin-local-v1'}
            for name in ('A', 'B', 'C'):
                sid = f'phase3-acceptance-{name}'
                service.create_session('green-field', name, 42, 'local-simulation', str(uuid5(NAMESPACE_URL, sid)), slot_id=sid)
                index = 0
                def view():
                    response = client.get(f'/api/sessions/{sid}')
                    response.raise_for_status()
                    return response.json()
                def command(category, **values):
                    nonlocal index
                    index += 1
                    state = view()
                    response = client.post(f'/api/simulation/sessions/{sid}/{category}', headers=headers, json={
                        'command_id': str(uuid5(NAMESPACE_URL, f'{sid}:{index}')),
                        'expected_run_id': state['run_id'], 'expected_version': state['state_version'], **values})
                    response.raise_for_status()
                if name == 'A':
                    unreported = [p['encounter_id'] for p in view()['patients'] if p['status'] in {'arrived', 'registered'}]
                    command('events', kind='mass_check_in', encounter_ids=unreported)
                command('control', operation='mode', dispatch_mode='automatic')
                for _ in range(90):
                    command('control', operation='step', seconds=60)
                check = client.get(f'/api/simulation/sessions/{sid}/replay-check', headers=headers).json()
                assert check['consistent']
                result = client.get(f'/api/simulation/sessions/{sid}/export', headers=headers).json()
                (output / f'scenario-{name}-export.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
                report['scenarios'].append({
                    'scenario': name, 'seed': 42, 'session_id': sid, 'run_id': view()['run_id'],
                    'minutes_advanced': 90, 'patients': len(view()['patients']),
                    'patient_statuses': dict(Counter(p['status'] for p in view()['patients'])),
                    'events': len(result['events']), 'event_types': dict(Counter(e['event_type'] for e in result['events'])),
                    'predictions': len(result['predictions']), 'observed_snapshots': result['analysis']['observed_snapshots'],
                    'metrics': result['analysis']['metrics'], 'replay': check,
                })
    (output / 'scenario-results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    for result in report['scenarios']:
        print(json.dumps({k: result[k] for k in ('scenario', 'patients', 'patient_statuses', 'events', 'observed_snapshots', 'metrics')}, ensure_ascii=False))
    print('Saved private acceptance evidence:', output)


if __name__ == '__main__':
    main()
