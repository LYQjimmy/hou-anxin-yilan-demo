"""Dashboard contracts exercised against the real API, models and temporary SQLite."""
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings
from houanxin.phase3.prediction import Predictor
from houanxin.schemas import parse_time


class DashboardIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor = Predictor(Settings().model_dir)
        assert cls.predictor.status['lightgbm']['status'] == 'loaded'

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=Path(self.folder.name), seed_defaults=False, background_clock=False)
        self.open()
        self.sid = self.create()

    def open(self):
        self.app = create_app(self.settings, self.predictor)
        self.client = TestClient(self.app, base_url='http://127.0.0.1:8765', client=('127.0.0.1', 50000))
        self.client.__enter__()
        self.service = self.app.state.service
        self.headers = {'X-HouAnxin-Client':'houanxin-local-v1', 'Authorization':'Bearer '+self.service.auth.credentials['simulation']}

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.folder.cleanup()

    def create(self):
        response = self.client.post('/api/simulation/sessions',headers=self.headers,json={'command_id':str(uuid4()),'clinic_id':'green-field','scenario':'A','seed':42})
        self.assertEqual(response.status_code,200,response.text)
        return response.json()['session_id']

    def view(self, sid=None):
        response = self.client.get('/api/sessions/'+(sid or self.sid))
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def command(self, category, operation, **values):
        state = self.view()
        body = {'command_id':str(uuid4()),'expected_run_id':state['run_id'],'expected_version':state['state_version'],
                'kind' if category=='events' else 'operation':operation,**values}
        prefix = 'hospital' if category=='hospital' else 'simulation'
        suffix = 'commands' if category=='hospital' else category
        path = f'/api/{prefix}/sessions/{self.sid}/{suffix}'
        response = self.client.post(path,headers=self.headers,json=body)
        self.assertEqual(response.status_code,200,response.text)
        return path, body, response.json()

    def test_dashboard_checkin_counts_preserve_cancellation_history(self):
        before = self.view()
        self.assertEqual(before['room_ids'],['room-1'])
        patient = next(p for p in before['patients'] if p['checked_in_at'] is None)
        self.command('hospital','check_in',encounter_id=patient['encounter_id'])
        after = self.view()
        self.assertEqual(after['checked_in_count'], before['checked_in_count']+1)
        self.command('hospital','cancel',encounter_id=patient['encounter_id'])
        terminal = next(p for p in self.view()['patients'] if p['encounter_id']==patient['encounter_id'])
        self.assertEqual(terminal['status'],'cancelled')
        self.assertIsNotNone(terminal['checked_in_at'])
        self.assertIsNone(terminal['prediction']['minutes'])

    def test_three_views_repredict_once_and_survive_restart(self):
        before = self.view()
        target = before['queue'][-1]['encounter_id']
        self.command('hospital','call_next')
        path, body, outcome = self.command('events','pause')
        state = self.view()
        patient = next(p for p in state['patients'] if p['encounter_id']==target)
        prediction = patient['prediction']
        self.assertEqual(prediction['source'],'lightgbm')
        self.assertEqual(prediction['state_version'],state['state_version'])
        self.assertEqual(prediction['previous_state_version'],state['state_version']-1)
        self.assertAlmostEqual(prediction['delta_minutes'],prediction['minutes']-prediction['previous_minutes'])
        duplicate = self.client.post(path,headers=self.headers,json=body)
        self.assertEqual(duplicate.json(),outcome)
        self.assertEqual(self.view()['state_version'],state['state_version'])
        self.client.__exit__(None,None,None)
        self.open()
        restored = next(p for p in self.view()['patients'] if p['encounter_id']==target)
        self.assertEqual(restored['prediction'],prediction)
        self.assertTrue(self.view()['paused'])

    def test_overdue_return_starts_a_new_comparison_episode(self):
        initial = self.view()['queue'][0]
        target = initial['encounter_id']
        self.command('hospital','call_next')
        self.command('hospital','overdue',encounter_id=target)
        self.assertEqual(self.view()['overdue_count'],1)
        self.command('hospital','recheck_in',encounter_id=target)
        state = self.view()
        patient = next(p for p in state['patients'] if p['encounter_id']==target)
        self.assertEqual(patient['status'],'waiting')
        self.assertEqual(patient['episode'],initial['episode']+1)
        self.assertEqual(state['overdue_count'],0)
        self.assertIsNone(patient['prediction']['previous_minutes'])
        self.assertIsNone(patient['prediction']['delta_minutes'])
        self.assertIsNone(patient['prediction']['previous_state_version'])

    def test_received_gap_never_claims_applied_state_or_valid_prediction(self):
        self.command('events','transmission_delay',seconds=30)
        self.command('events','pause')
        self.command('events','transmission_delay',seconds=0)
        state = self.view()
        log = self.client.get(f'/api/simulation/sessions/{self.sid}/events',headers=self.headers).json()['events']
        buffered = [e for e in log if parse_time(e['recorded_at'])<=parse_time(state['simulation_time']) and not e['received']]
        self.assertTrue(buffered)
        self.assertTrue(state['stale'])
        self.assertFalse(state['paused'])
        self.assertTrue(all(p['prediction']['minutes'] is None for p in state['patients']))
        self.command('control','step',seconds=31)
        self.assertTrue(self.view()['paused'])
        self.assertFalse(self.view()['stale'])

    def test_reset_preserves_other_session_and_unobserved_labels(self):
        other = self.create()
        before = self.view(other)
        self.command('events','pause')
        analysis = self.client.get(f'/api/simulation/sessions/{self.sid}/analysis',headers=self.headers).json()
        self.assertEqual(analysis['observed_snapshots'],0)
        self.assertTrue(all(r['actual_wait_minutes'] is None for r in analysis['history']))
        old_run = self.view()['run_id']
        self.command('control','reset')
        self.assertNotEqual(old_run,self.view()['run_id'])
        self.assertEqual(before['state_version'],self.view(other)['state_version'])
        self.assertEqual(before['run_id'],self.view(other)['run_id'])
        self.assertIsNotNone(self.service.store.db.execute('SELECT run_id FROM runs WHERE run_id=? AND archived=1',(old_run,)).fetchone())
