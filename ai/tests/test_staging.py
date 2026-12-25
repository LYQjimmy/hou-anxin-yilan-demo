"""Deployment security tests. PostgreSQL tests use an isolated local server."""
import base64
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4
import zipfile

from fastapi.testclient import TestClient
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings, DomainError
from houanxin.phase3.prediction import Predictor
from houanxin.phase3.security import Authorization, COOKIE
from houanxin.phase3.service import Coordinator
from houanxin.phase3.staging import settings_from_env, unpack_model
from houanxin.phase3.storage import Store
from houanxin.phase3.postgres import PostgresStore
from houanxin.phase3.contracts import ClinicalCommand, EventCommand, ControlCommand
from houanxin.phase2.learning import predict_bundle


class DeploymentSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor = Predictor(Settings().model_dir, ("lightgbm",), 1)
        assert cls.predictor.status['lightgbm']['status'] == 'loaded'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root/'assets').mkdir()
        (self.root/'index.html').write_text('<h1>static staging shell</h1>')
        self.tokens = {role:secrets.token_urlsafe(48) for role in ('hospital','simulation')}
        self.settings = Settings(environment='staging',data_dir=self.root/'data',static_dir=self.root,
            database_url='postgresql://example:example@db.invalid/example?sslmode=verify-full',
            origins=('https://staging.example',),public_origin='https://staging.example',
            credentials=self.tokens, seed_defaults=True, background_clock=False, management_enabled=True,
            model_names=('lightgbm',),model_threads=1,max_sessions=9,max_running=1)
        # Security boundary tests don't claim to verify PG. The separate class
        # below exercises the real database without replacing the store.
        self.patcher = patch('houanxin.phase3.postgres.PostgresStore',side_effect=lambda directory,*args:Store(directory))
        self.patcher.start()
        self.app = create_app(self.settings,self.predictor)
        self.client = TestClient(self.app,base_url='https://staging.example',client=('203.0.113.8',44000),
            headers={'X-Forwarded-Proto':'https','Origin':'https://staging.example','X-HouAnxin-Client':'houanxin-local-v1'})
        self.client.__enter__()
        self.service=self.app.state.service

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.patcher.stop()
        self.tmp.cleanup()

    def login(self,role='simulation'):
        return self.client.post('/api/auth/login',json={'role':role,'token':self.tokens[role]})

    def test_three_same_origin_pages_and_no_model_download(self):
        for route in ['/', '/hospital','/simulation']:
            response=self.client.get(route)
            self.assertEqual(response.status_code,200)
            self.assertIn("frame-ancestors 'none'",response.headers['content-security-policy'])
        for route in ['/models/lightgbm.joblib','/ai/houanxin/phase3/staging.py','/etc/secrets/houanxin-model.b64','/api/no-such-path']:
            self.assertEqual(self.client.get(route).status_code,404)

    def test_host_https_origin_and_forwarded_identity(self):
        self.assertEqual(self.client.get('/api/clinics',headers={'Host':'evil.example'}).status_code,403)
        self.assertEqual(self.client.get('http://staging.example/api/clinics',headers={'X-Forwarded-Proto':'http'}).status_code,403)
        self.assertEqual(self.client.get('/api/clinics',headers={'Origin':'https://evil.example'}).status_code,403)
        self.assertEqual(self.client.get('/api/health',headers={'X-Forwarded-Proto':''}).status_code,200)
        self.assertEqual(self.client.get('/api/auth/me',headers={'X-Forwarded-For':'127.0.0.1'}).status_code,401)

    def test_secure_cookie_role_and_csrf(self):
        response=self.login('hospital')
        cookie=response.headers['set-cookie'].lower()
        for flag in ['secure','httponly','samesite=strict','path=/api']:
            self.assertIn(flag,cookie)
        self.assertEqual(self.client.post('/api/simulation/sessions',json={'command_id':str(uuid4()),'clinic_id':'green-field','scenario':'A','seed':42}).status_code,403)
        self.assertEqual(self.client.post('/api/auth/logout',json={},headers={'Origin':''}).status_code,403)
        self.assertEqual(self.client.post('/api/auth/logout',json={},headers={'X-HouAnxin-Client':''}).status_code,403)
        self.assertEqual(self.client.post('/api/auth/logout',json={}).status_code,200)
        self.assertEqual(self.client.get('/api/auth/me').status_code,401)

    def test_management_default_closed(self):
        app=create_app(replace(self.settings,data_dir=self.root/'closed',management_enabled=False),self.predictor)
        with TestClient(app,base_url='https://staging.example',headers=self.client.headers) as client:
            self.assertEqual(client.get('/api/health').status_code,200)
            self.assertEqual(client.get('/api/auth/me').status_code,503)
            self.assertEqual(client.post('/api/auth/login',json={'role':'simulation','token':self.tokens['simulation']}).status_code,503)

    def test_cookie_revocation_on_secret_rotation_preserves_owner(self):
        self.assertEqual(self.login().status_code,200)
        owner=self.service._slot('demo-green-field')['owner']
        rotated={**self.tokens,'simulation':secrets.token_urlsafe(48)}
        self.service.auth=Authorization(self.service.store,rotated)
        self.assertEqual(self.client.get('/api/auth/me').status_code,401)
        self.assertEqual(self.service.auth.principal_for_token(rotated['simulation']).actor,owner)

    def test_limits_and_no_secret_echo(self):
        response=self.client.post('/api/auth/login',json={'role':'simulation','token':self.tokens['simulation'],'extra':'bad'})
        self.assertEqual(response.status_code,422)
        self.assertNotIn(self.tokens['simulation'],response.text)
        response=self.client.post('/api/auth/login',content=b'x'*65537,headers={'Content-Length':'2'})
        self.assertEqual(response.status_code,413)
        for _ in range(15): self.client.post('/api/auth/login',json={'role':'simulation','token':'invalid'*8})
        self.assertEqual(self.login().status_code,429)

    def test_fixed_lightgbm_preprocessing_and_threads(self):
        row=self.service.store.db.execute('SELECT features_json,models_json FROM predictions LIMIT 1').fetchone()
        features,models=json.loads(row[0]),json.loads(row[1])
        self.assertAlmostEqual(models['lightgbm']['minutes'],predict_bundle(self.predictor.bundles['lightgbm'],[features])[0],places=10)
        self.assertNotIn('random_forest',models)
        self.assertEqual(self.predictor.status['random_forest']['status'],'disabled')

    def test_capacity_limits_preserve_committed_records(self):
        s=self.service
        principal=s.auth.principal_for_token(self.tokens['simulation'])
        sid='demo-green-field'
        before=s.view(sid)
        body=ControlCommand(command_id=uuid4(),expected_run_id=before['run_id'],expected_version=before['state_version'],operation='start')
        s.mutate(sid,principal,'control',body)
        self.assertIn(sid,s.running_ids)
        other=s.view('demo-star') if 'demo-star' in s.engines else s.view(next(k for k in s.engines if k!=sid))
        with self.assertRaises(DomainError):
            s.mutate(other['session_id'],principal,'control',ControlCommand(command_id=uuid4(),expected_run_id=other['run_id'],expected_version=other['state_version'],operation='start'))
        count=s.store.db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0]
        s.settings=replace(s.settings,max_predictions=count,max_sessions=8)
        prior=s.view(sid)
        s.tick({sid:5})
        after=s.view(sid)
        self.assertEqual(after['control_status'],'paused')
        self.assertEqual(after['state_version'],prior['state_version'])
        self.assertEqual(after['patients'],prior['patients'])
        self.assertEqual(s.store.db.execute('SELECT COUNT(*) FROM predictions').fetchone()[0],count)
        self.assertNotIn(sid,s.running_ids)
        with self.assertRaises(DomainError):s.create_session('green-field','A',42,principal.actor,str(uuid4()))

    def test_staging_config_fails_closed(self):
        self.assertFalse(replace(self.settings,management_enabled=None).management_enabled)
        for change in [dict(environment='production'),dict(database_url=None),dict(public_origin='http://staging.example'),
                       dict(database_url='postgresql://u:p@host/db?sslmode=require'),dict(credentials=None),
                       dict(database_url='postgresql://u:p@host-pooler/db?sslmode=verify-full'),
                       dict(origins=('*',)),dict(credentials={'hospital':'x'*48,'simulation':'x'*48})]:
            with self.assertRaises(ValueError): replace(self.settings,**change)
        with self.assertRaises(ValueError): settings_from_env({})

    def test_model_package_integrity_and_traversal(self):
        from houanxin.phase3 import staging
        trusted=json.loads(Path(staging.__file__).with_name('model_manifest.json').read_text())
        for bad in [False,True]:
            content=io.BytesIO()
            with zipfile.ZipFile(content,'w') as z:
                for name in trusted:
                    z.writestr('../outside' if bad and name=='selection.json' else name,(Settings().model_dir/name).read_bytes())
            package=self.root/'model.b64'; package.write_bytes(base64.b64encode(content.getvalue()))
            if bad:
                with self.assertRaises(ValueError):unpack_model(package,self.root/'model')
            else:
                unpack_model(package,self.root/'model')
                self.assertEqual((self.root/'model/lightgbm.joblib').read_bytes(),(Settings().model_dir/'lightgbm.joblib').read_bytes())
        content=io.BytesIO()
        with zipfile.ZipFile(content,'w') as z:
            for name in trusted:z.writestr(name,b'tampered')
        package.write_bytes(base64.b64encode(content.getvalue()))
        with self.assertRaises(ValueError):unpack_model(package,self.root/'bad-model')
        self.assertFalse((self.root/'bad-model').exists())


@unittest.skipUnless(os.environ.get('HOUANXIN_TEST_POSTGRES_URL'), 'isolated PostgreSQL URL not supplied')
class PostgreSQLIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url=os.environ['HOUANXIN_TEST_POSTGRES_URL']
        if urlsplit(cls.url).hostname not in {'127.0.0.1','localhost'}:
            raise ValueError('Automatic test schema cleanup is restricted to a local test server')
        cls.predictor=Predictor(Settings().model_dir,('lightgbm',),1)

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.schema='houanxin_test_'+uuid4().hex
        self.settings=Settings(data_dir=Path(self.tmp.name),database_url=self.url,database_schema=self.schema,
                               seed_defaults=False,background_clock=False)
        self.s=Coordinator(self.settings,self.predictor)
        self.actor=self.s.auth.principal_for_token(self.s.auth.credentials['simulation'])
        self.sid=self.s.create_session('green-field','A',42,self.actor.actor,str(uuid4()))['session_id']

    def tearDown(self):
        import psycopg
        from psycopg import sql
        self.s.close()
        with psycopg.connect(self.url,autocommit=True) as db:
            # Only the unique schema created by this test; never user/demo data.
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
        self.tmp.cleanup()

    def command(self,category,kind,**values):
        state=self.s.view(self.sid)
        data=dict(command_id=uuid4(),expected_run_id=state['run_id'],expected_version=state['state_version'],**values)
        cls=ClinicalCommand if category=='hospital' else EventCommand if category=='events' else ControlCommand
        data['kind' if category=='events' else 'operation']=kind
        body=cls(**data)
        result=self.s.mutate(self.sid,self.actor,category,body)
        return body,result

    def test_actual_database_transactions_duplicates_and_restart(self):
        before=self.s.view(self.sid)
        body,result=self.command('hospital','call_next')
        self.assertEqual(self.s.mutate(self.sid,self.actor,'hospital',body),result)
        after=self.s.view(self.sid)
        self.assertEqual(after['state_version'],before['state_version']+1)
        self.assertEqual(after['patients'][0]['status'],'called')
        self.command('events','pause')
        after=self.s.view(self.sid)
        self.assertTrue(after['paused'])
        self.assertTrue(self.s.replay_check(self.sid,self.actor)['consistent'])
        self.s.close(); self.s=Coordinator(self.settings,self.predictor)
        restored=self.s.view(self.sid)
        for field in ['run_id','state_version','patients','paused','simulation_time']:
            self.assertEqual(after[field],restored[field])

    def test_rollback_and_reset_isolation(self):
        other=self.s.create_session('green-field','B',43,self.actor.actor,str(uuid4()))['session_id']
        other_before=self.s.view(other)
        before=self.s.view(self.sid)
        with self.assertRaises(DomainError):self.command('hospital','finish_service',encounter_id=before['queue'][0]['encounter_id'])
        self.assertEqual(self.s.view(self.sid)['state_version'],before['state_version'])
        self.command('control','reset')
        self.assertEqual(self.s.view(other)['run_id'],other_before['run_id'])
        self.assertEqual(self.s.view(other)['state_version'],other_before['state_version'])
        self.assertEqual(self.s.store.db.execute('SELECT COUNT(*) FROM runs WHERE session_id=?',(self.sid,)).fetchone()[0],2)

    def test_new_process_fences_previous_writer(self):
        second=Coordinator(self.settings,self.predictor)
        try:
            with self.assertRaises(DomainError):self.s.view(self.sid)
            with self.assertRaises(DomainError):
                with self.s.store.transaction() as db:db.execute("UPDATE sessions SET state_version=99")
            self.assertEqual(second.view(self.sid)['state_version'],1)
        finally:second.close()

    def test_synthetic_marker_and_transaction_rollback(self):
        self.assertEqual(dict(self.s.store.db.execute('SELECT key,value FROM metadata'))['data_origin'],'synthetic')
        with self.assertRaises(RuntimeError):
            with self.s.store.transaction() as db:
                db.execute('UPDATE sessions SET state_version=17 WHERE session_id=?',(self.sid,))
                raise RuntimeError('rollback')
        self.assertEqual(self.s.view(self.sid)['state_version'],1)


if __name__=='__main__':unittest.main()
