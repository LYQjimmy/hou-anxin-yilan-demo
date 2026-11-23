"""Local API integration against real saved Phase 2 models and isolated SQLite."""

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from houanxin.features import FEATURE_NAMES
from houanxin.phase2.learning import predict_bundle
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings
from houanxin.phase3.engine import InteractiveSimulation
from houanxin.phase3.prediction import Predictor
from houanxin.phase3.scenarios import demo_scenario
from houanxin.schemas import canonical, parse_time


class Phase3API(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor = Predictor(Settings().model_dir)
        assert cls.predictor.status['lightgbm']['status'] == 'loaded'

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=Path(self.folder.name), seed_defaults=False, background_clock=False)
        self.open()
        self.sid = self.create('A')

    def open(self):
        self.app = create_app(self.settings, self.predictor)
        self.client = TestClient(self.app, base_url='http://127.0.0.1:8765', client=('127.0.0.1', 50000))
        self.client.__enter__()
        self.service = self.app.state.service
        self.headers = {'X-HouAnxin-Client': 'houanxin-local-v1',
                        'Authorization': 'Bearer ' + self.service.auth.credentials['simulation']}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.folder.cleanup()

    def create(self, scenario):
        response = self.client.post('/api/simulation/sessions', headers=self.headers, json={
            'command_id': str(uuid4()), 'clinic_id': 'green-field', 'scenario': scenario, 'seed': 42})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['session_id']

    def view(self, sid=None):
        response = self.client.get('/api/sessions/' + (sid or self.sid))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def command(self, category, command, sid=None, expected=200, **values):
        sid = sid or self.sid
        state = self.view(sid)
        body = {'command_id': str(uuid4()), 'expected_run_id': state['run_id'], 'expected_version': state['state_version'],
                ('kind' if category == 'events' else 'operation'): command, **values}
        prefix = 'hospital' if category == 'hospital' else 'simulation'
        suffix = 'commands' if category == 'hospital' else category
        response = self.client.post(f'/api/{prefix}/sessions/{sid}/{suffix}', headers=self.headers, json=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response

    def analysis(self, sid=None):
        return self.client.get(f'/api/simulation/sessions/{sid or self.sid}/analysis', headers=self.headers).json()

    def first(self):
        return self.view()['queue'][0]['encounter_id']

    def test_api_startup_real_models_and_contract(self):
        health = self.client.get('/api/health')
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()['models']['lightgbm']['status'], 'loaded')
        row = self.service.store.db.execute('SELECT features_json,models_json FROM predictions LIMIT 1').fetchone()
        features, models = json.loads(row[0]), json.loads(row[1])
        self.assertEqual(set(features), set(FEATURE_NAMES))
        self.assertAlmostEqual(models['lightgbm']['minutes'], predict_bundle(self.predictor.bundles['lightgbm'], [features])[0], places=10)
        self.assertEqual(len(self.client.get('/api/clinics').json()['clinics']), 8)

    def test_manual_call_visible_to_patient_and_not_number_order(self):
        target = self.view()['queue'][-1]
        self.command('events', 'priority', encounter_id=target['encounter_id'])
        self.command('hospital', 'call_next')
        found = self.client.get(f'/api/sessions/{self.sid}/patients/{target["ticket"]}').json()
        self.assertEqual(found['status'], 'called')
        self.assertIsNone(found['prediction']['minutes'])
        self.assertEqual(self.view()['queue'][0]['status'], 'waiting')
        self.assertLess(self.view()['queue'][0]['ticket'], target['ticket'])

    def test_invalid_transition_rolls_back_all_changes(self):
        before = self.view()
        event_count = self.service.store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        self.command('hospital', 'finish_service', encounter_id=self.first(), expected=409)
        after = self.view()
        self.assertEqual(after['state_version'], before['state_version'])
        self.assertEqual(event_count, self.service.store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0])

    def test_overdue_return_is_new_episode_and_called_by_queue(self):
        first = self.first()
        self.command('hospital', 'call_next')
        self.command('hospital', 'overdue', encounter_id=first)
        self.command('hospital', 'recheck_in', encounter_id=first)
        returned = next(p for p in self.view()['patients'] if p['encounter_id'] == first)
        self.assertEqual(returned['episode'], 2)
        self.assertEqual(returned['status'], 'waiting')
        self.assertNotEqual(self.first(), first)
        self.command('hospital', 'call_next')
        self.assertNotEqual(self.view()['active_ticket'], returned['ticket'])

    def test_cancel_is_censored_not_zero_or_completed(self):
        first = self.first()
        self.command('hospital', 'cancel', encounter_id=first)
        rows = self.service.store.db.execute('SELECT * FROM predictions WHERE encounter_id=?', (first,)).fetchall()
        self.assertTrue(rows)
        self.assertTrue(all(r['outcome_status'] == 'cancelled' and r['actual_wait_minutes'] is None for r in rows))
        self.assertEqual(self.view()['patients'][0]['status'], 'cancelled')
        self.command('hospital', 'check_in', encounter_id=first, expected=409)

    def test_checkin_and_mass_checkin_are_validated_transactionally(self):
        state = self.view()
        unreported = [p['encounter_id'] for p in state['patients'] if p['status'] in {'registered', 'arrived'}]
        self.command('events', 'mass_check_in', encounter_ids=[unreported[0], self.first()], expected=409)
        self.assertEqual(self.view()['state_version'], state['state_version'])
        self.command('hospital', 'check_in', encounter_id=unreported[0])
        self.command('events', 'mass_check_in', encounter_ids=unreported[1:])
        self.assertEqual(self.view()['waiting_count'], 8)

    def test_pause_and_resume_trigger_versioned_predictions(self):
        before = self.view()
        self.command('events', 'pause')
        after = self.view()
        self.assertTrue(after['paused'])
        self.assertGreater(after['state_version'], before['state_version'])
        row = self.service.store.db.execute('SELECT features_json FROM predictions ORDER BY state_version DESC LIMIT 1').fetchone()
        self.assertTrue(json.loads(row[0])['known_paused'])
        self.command('hospital', 'call_next', expected=409)
        self.command('events', 'resume')
        self.assertFalse(self.view()['paused'])

    def test_duplicate_command_and_conflicting_reuse(self):
        state = self.view()
        body = {'command_id': str(uuid4()), 'expected_run_id': state['run_id'], 'expected_version': state['state_version'], 'operation': 'call_next'}
        url = f'/api/hospital/sessions/{self.sid}/commands'
        first = self.client.post(url, headers=self.headers, json=body)
        second = self.client.post(url, headers=self.headers, json=body)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.view()['state_version'], state['state_version'] + 1)
        body['operation'] = 'pause'
        self.assertEqual(self.client.post(url, headers=self.headers, json=body).status_code, 409)

    def test_stale_revision_rejected(self):
        state = self.view()
        self.command('events', 'pause')
        body = {'command_id': str(uuid4()), 'expected_run_id': state['run_id'], 'expected_version': state['state_version'], 'operation': 'call_next'}
        response = self.client.post(f'/api/hospital/sessions/{self.sid}/commands', headers=self.headers, json=body)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'STALE_REVISION')

    def test_reset_only_selected_run_keeps_archived_history(self):
        other = self.create('B')
        original, untouched = self.view(), self.view(other)
        self.command('hospital', 'call_next')
        self.command('control', 'reset')
        reset = self.view()
        self.assertNotEqual(reset['run_id'], original['run_id'])
        self.assertEqual(reset['generation'], 2)
        self.assertEqual(self.view(other)['run_id'], untouched['run_id'])
        self.assertEqual(self.view(other)['state_version'], untouched['state_version'])
        archived = self.service.store.db.execute('SELECT archived FROM runs WHERE run_id=?', (original['run_id'],)).fetchone()
        self.assertEqual(archived[0], 1)
        self.assertEqual(reset['queue'][0]['prediction']['minutes'], original['queue'][0]['prediction']['minutes'])

    def test_other_owner_cannot_be_reset(self):
        with self.service.store.transaction() as db:
            db.execute('UPDATE sessions SET owner=? WHERE session_id=?', ('another-owner', self.sid))
        self.command('control', 'reset', expected=403)

    def test_cross_session_patient_rejected(self):
        other = self.create('B')
        self.command('hospital', 'cancel', sid=other, encounter_id=self.first(), expected=409)

    def test_server_requires_role_and_not_only_cors(self):
        state = self.view()
        payload = {'command_id': str(uuid4()), 'expected_run_id': state['run_id'], 'expected_version': 1, 'operation': 'reset'}
        url = f'/api/simulation/sessions/{self.sid}/control'
        headers = {'X-HouAnxin-Client': 'houanxin-local-v1', 'Origin': 'http://127.0.0.1:4300'}
        self.assertEqual(self.client.post(url, headers=headers, json=payload).status_code, 401)
        headers['Authorization'] = 'Bearer ' + self.service.auth.credentials['hospital']
        self.assertEqual(self.client.post(url, headers=headers, json=payload).status_code, 403)

    def test_cookie_login_logout_and_csrf_boundary(self):
        headers = {'X-HouAnxin-Client': 'houanxin-local-v1', 'Origin': 'http://127.0.0.1:4300'}
        response = self.client.post('/api/auth/login', headers=headers, json={'role': 'hospital', 'token': self.service.auth.credentials['hospital']})
        self.assertEqual(response.status_code, 200)
        self.assertIn('HttpOnly', response.headers['set-cookie'])
        self.assertIn('SameSite=strict', response.headers['set-cookie'])
        self.assertEqual(self.client.get('/api/auth/me').status_code, 200)
        self.assertEqual(self.client.post('/api/auth/logout', headers={'X-HouAnxin-Client': 'houanxin-local-v1'}).status_code, 403)
        self.assertEqual(self.client.post('/api/auth/logout', headers=headers).status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me').status_code, 401)

    def test_loopback_host_origin_proxy_and_forged_environment(self):
        for headers in ({'Host': 'attacker.example'}, {'Origin': 'https://attacker.example'}, {'X-Forwarded-For': '127.0.0.1'}):
            self.assertEqual(self.client.get('/api/health', headers=headers).status_code, 403)
        self.assertEqual(self.client.post('/api/auth/login', json={}).status_code, 403)
        self.command('events', 'pause', expected=422, data_origin='production')
        self.command('control', 'speed', expected=422, speed=1000)

    def test_delayed_receipts_hide_predictions_and_future_truth(self):
        self.command('events', 'transmission_delay', seconds=60)
        self.command('hospital', 'call_next')
        state = self.view()
        self.assertTrue(state['stale'])
        self.assertIsNone(state['current_ticket'])
        self.assertTrue(all(p['prediction']['minutes'] is None for p in state['patients']))
        self.assertEqual(self.analysis()['observed_snapshots'], 0)
        self.command('control', 'step', seconds=61)
        self.assertFalse(self.view()['stale'])
        self.assertIsNotNone(self.view()['current_ticket'])
        self.assertGreater(self.analysis()['observed_snapshots'], 0)

    def test_failed_clock_marks_response_stale(self):
        self.command('control', 'start')
        with self.service.store.transaction() as db:
            db.execute("UPDATE runs SET updated_at='2020-01-01T00:00:00+00:00' WHERE run_id=?", (self.view()['run_id'],))
        self.assertTrue(self.view()['stale'])
        self.assertTrue(all(p['prediction']['minutes'] is None for p in self.view()['queue']))

    def test_clock_advances_without_patient_requests_and_speed(self):
        initial = parse_time(self.view()['simulation_time'])
        self.command('control', 'speed', speed=10)
        self.command('control', 'start')
        self.service.tick({self.sid: 3})
        self.assertEqual(parse_time(self.view()['simulation_time']) - initial, timedelta(seconds=30))
        self.command('control', 'pause')
        self.service.tick({self.sid: 3})
        self.assertEqual(parse_time(self.view()['simulation_time']) - initial, timedelta(seconds=30))

    def test_reading_does_not_advance_clock(self):
        before = self.view()
        for _ in range(4):
            after = self.view()
        self.assertEqual(before['simulation_time'], after['simulation_time'])
        self.assertEqual(before['state_version'], after['state_version'])

    def test_restart_restores_live_job_rng_and_journal(self):
        self.command('hospital', 'call_next')
        self.command('hospital', 'start_service', encounter_id=self.view()['patients'][0]['encounter_id'])
        self.command('control', 'step', seconds=10)
        self.command('events', 'pause')
        expected = deepcopy(self.service.engines[self.sid].state)
        events = canonical(self.service.engines[self.sid].events)
        self.client.__exit__(None, None, None)
        self.open()
        self.assertEqual(self.service.engines[self.sid].state, expected)
        self.assertEqual(canonical(self.service.engines[self.sid].events), events)
        self.command('events', 'resume')
        self.command('control', 'step', seconds=600)
        self.assertEqual(self.view()['patients'][0]['status'], 'completed')
        response = self.client.get(f'/api/simulation/sessions/{self.sid}/replay-check', headers=self.headers)
        self.assertTrue(response.json()['consistent'])

    def test_manual_completion_uses_elapsed_not_planned_duration(self):
        first = self.first()
        self.command('hospital', 'call_next')
        self.command('hospital', 'start_service', encounter_id=first)
        self.command('control', 'step', seconds=5)
        self.command('hospital', 'finish_service', encounter_id=first)
        self.assertAlmostEqual(self.service.engines[self.sid].state['completions'][0]['active_service_minutes'], 5 / 60)
        self.assertEqual(self.view()['patients'][0]['status'], 'completed')

    def test_unobserved_analysis_and_export_have_no_fake_labels(self):
        result = self.analysis()
        self.assertEqual(result['observed_snapshots'], 0)
        self.assertIsNone(result['metrics']['lightgbm']['mae'])
        response = self.client.get(f'/api/simulation/sessions/{self.sid}/export', headers=self.headers)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(all(r['actual_wait_minutes'] is None for r in result['predictions']))
        for secret in self.service.auth.credentials.values():
            self.assertNotIn(secret, response.text)
        self.assertNotIn('_jobs', response.text)
        self.assertNotIn('remaining_service', response.text)

    def test_observed_metrics_calculated_from_real_calls(self):
        self.command('control', 'step', seconds=60)
        self.command('hospital', 'call_next')
        data = self.analysis()
        self.assertGreater(data['matched_snapshots'], 0)
        rows = self.service.store.db.execute("SELECT * FROM predictions WHERE outcome_status='observed'").fetchall()
        errors = [abs(json.loads(r['models_json'])['lightgbm']['minutes'] - r['actual_wait_minutes']) for r in rows]
        self.assertAlmostEqual(data['metrics']['lightgbm']['mae'], sum(errors) / len(errors))

    def test_three_scenarios_replay_and_reset_reproduce_service_draws(self):
        for scenario in ('A', 'B', 'C'):
            sid = self.create(scenario)
            results = []
            for generation in (1, 2):
                self.command('control', 'mode', sid=sid, dispatch_mode='automatic')
                for _ in range(9):
                    self.command('control', 'step', sid=sid, seconds=600)
                engine = self.service.engines[sid]
                results.append([(p['ticket'], p['status'], p['called_at'], p['service_ended_at']) for p in engine.state['patients'].values()])
                check = self.client.get(f'/api/simulation/sessions/{sid}/replay-check', headers=self.headers)
                self.assertTrue(check.json()['consistent'], check.text)
                self.assertGreater(self.analysis(sid)['observed_snapshots'], 0)
                if generation == 1:
                    self.command('control', 'reset', sid=sid)
            self.assertEqual(results[0], results[1])

    def test_delay_change_doctor_and_early_close(self):
        sid = self.create('B')
        self.command('events', 'delay_open', sid=sid, minutes=5)
        self.command('control', 'step', sid=sid, seconds=600)
        self.assertFalse(self.view(sid)['opened'])
        self.command('control', 'step', sid=sid, seconds=450)
        self.assertTrue(self.view(sid)['opened'])
        other_doctor = self.view(sid)['available_doctors'][-1]
        self.command('events', 'change_doctor', sid=sid, doctor_id=other_doctor)
        self.assertEqual(self.view(sid)['doctor_ids'], [other_doctor])
        self.assertEqual(self.view(sid)['doctor_display'], '支援醫師')
        self.command('events', 'close', sid=sid)
        self.assertTrue(self.view(sid)['closed'])
        self.assertEqual(self.view(sid)['waiting_count'], 0)
        self.command('hospital', 'call_next', sid=sid, expected=409)

    def test_missing_model_and_inference_failure_are_explicit_fallback(self):
        engine = self.service.engines[self.sid]
        with tempfile.TemporaryDirectory() as empty:
            missing = Predictor(Path(empty))
        result = missing.compute(engine.state, engine.now, 1)
        self.assertTrue(all(p['primary']['source'] == 'rules_fallback' for p in result.values()))
        with patch('houanxin.phase3.prediction.predict_bundle', side_effect=ValueError('failed')):
            result = self.predictor.compute(engine.state, engine.now, 1)
        self.assertTrue(all(p['primary']['status'] == 'fallback' for p in result.values()))

    def test_future_heap_is_not_a_prediction_feature(self):
        engine = self.service.engines[self.sid]
        before = self.predictor.compute(engine.state, engine.now, 1)
        clone = deepcopy(engine)
        clone._heap = []
        after = self.predictor.compute(clone.state, clone.now, 1)
        for encounter in before:
            self.assertEqual(before[encounter]['features'], after[encounter]['features'])
            self.assertEqual(set(before[encounter]['models']), set(after[encounter]['models']))
            for model in before[encounter]['models']:
                # RF parallel floating-point summation can differ at 1e-15.
                self.assertAlmostEqual(before[encounter]['models'][model]['minutes'], after[encounter]['models'][model]['minutes'], places=12)

    def test_second_process_database_writer_lock(self):
        from houanxin.phase3.storage import Store
        with self.assertRaises(RuntimeError):
            Store(self.settings.data_dir)

    def test_storage_failure_rolls_back_state_events_and_predictions(self):
        before = self.view()
        event_count = self.service.store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        with patch.object(self.predictor, 'compute', side_effect=RuntimeError('test write failure')):
            with self.assertRaises(RuntimeError):
                self.command('hospital', 'call_next')
        after = self.view()
        self.assertEqual(before['state_version'], after['state_version'])
        self.assertEqual(before['patients'], after['patients'])
        self.assertEqual(event_count, self.service.store.db.execute('SELECT COUNT(*) FROM events').fetchone()[0])

    def test_unknown_doctor_uses_labeled_rules_not_claimed_ai(self):
        engine = self.service.engines[self.sid]
        state = deepcopy(engine.state)
        original = state['rooms']['room-1']['doctor_id']
        state['rooms']['room-1']['doctor_id'] = 'unseen-doctor'
        state['doctors']['unseen-doctor'] = {**state['doctors'][original], 'doctor_id': 'unseen-doctor'}
        result = self.predictor.compute(state, engine.now, 1)
        self.assertTrue(all(r['primary']['source'] == 'rules_fallback' for r in result.values()))
        self.assertTrue(all('lightgbm' not in r['models'] for r in result.values()))

    def test_old_manual_completion_timer_cannot_finish_next_patient(self):
        engine = InteractiveSimulation(demo_scenario('green-field', 'A', 'timer-regression', 1), 42)
        engine.advance_to(engine.scenario.session.scheduled_start)
        first, second = list(engine.state['patients'])[:2]
        engine.execute('call_next', {})
        engine.execute('start_service', {'encounter_id': first})
        old_finish = engine.now + timedelta(seconds=engine._jobs['room-1']['remaining'])
        engine.advance_to(engine.now + timedelta(seconds=1))
        engine.execute('finish_service', {'encounter_id': first})
        engine.execute('call_next', {})
        with patch.object(engine, '_sample_seconds', return_value=3600):
            engine.execute('start_service', {'encounter_id': second})
        engine.advance_to(old_finish)
        self.assertEqual(engine.state['patients'][second]['status'], 'in_service')

    def test_manual_return_supersedes_scheduled_recheck(self):
        engine = InteractiveSimulation(demo_scenario('green-field', 'C', 'return-regression', 1), 42)
        engine.advance_to(engine.scenario.session.scheduled_start)
        first = list(engine.state['patients'])[0]
        engine.execute('mode', {'dispatch_mode': 'automatic'})
        for _ in range(30):
            if engine.state['patients'][first]['status'] == 'overdue':
                break
            engine.advance_to(engine.next_step_time())
        self.assertEqual(engine.state['patients'][first]['status'], 'overdue')
        engine.execute('recheck_in', {'encounter_id': first})
        engine.advance_to(engine.now + timedelta(minutes=5))
        self.assertEqual(engine.state['patients'][first]['episode'], 2)
        self.assertNotEqual(engine.state['patients'][first]['status'], 'overdue')


if __name__ == '__main__':
    unittest.main()
