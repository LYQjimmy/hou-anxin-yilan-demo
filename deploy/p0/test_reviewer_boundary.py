import os
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

sys.path.insert(0, r"C:\Users\user\HouAnxin-AI")
from fastapi.testclient import TestClient
from houanxin.phase3.app import create_app
from houanxin.phase3.config import Settings
from houanxin.phase3.prediction import Predictor
from reviewer_boundary import consume_budget, gateway_token, install_guard


class ReviewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor = Predictor(Settings().model_dir, ("lightgbm",), 1)
        assert cls.predictor.status["lightgbm"]["status"] == "loaded"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.credentials = {"hospital": "hospital-private-test-" * 4, "simulation": "simulation-private-test-" * 4}
        self.settings = Settings(data_dir=Path(self.temp.name), background_clock=False, credentials=self.credentials,
                                 model_names=("lightgbm",), model_threads=1)
        self.open()

    def open(self):
        self.app = install_guard(create_app(self.settings, self.predictor), gateway_token(self.credentials["simulation"]))
        self.client = TestClient(self.app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))
        self.client.__enter__()
        self.headers = {"Authorization": "Bearer " + self.credentials["simulation"],
                        "X-HouAnxin-Gateway": gateway_token(self.credentials["simulation"]),
                        "X-HouAnxin-Client": "houanxin-local-v1", "Origin": "http://127.0.0.1:4300"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def body(self, **extra):
        current = self.client.get("/api/sessions/demo-green-field").json()
        return {"command_id": str(uuid4()), "expected_run_id": current["run_id"],
                "expected_version": current["state_version"], **extra}

    def test_model_and_public_read(self):
        current = self.client.get("/api/sessions/demo-green-field").json()
        self.assertTrue(any(p["prediction"]["source"] == "lightgbm" for p in current["patients"]))

    def test_gateway_and_original_role_required(self):
        body = self.body(operation="call_next")
        path = "/api/hospital/sessions/demo-green-field/commands"
        self.assertEqual(self.client.post(path, json=body).status_code, 403)
        headers = {k: v for k, v in self.headers.items() if k != "Authorization"}
        self.assertEqual(self.client.post(path, headers=headers, json=body).status_code, 401)
        self.assertEqual(self.client.post(path, headers=self.headers, json=body).status_code, 200)
        after = self.client.get("/api/sessions/demo-green-field").json()
        self.assertIsNotNone(after["current_ticket"])

    def test_scope_does_not_include_other_sessions_or_creation_or_login(self):
        for path in ("/api/simulation/sessions", "/api/auth/login", "/api/hospital/sessions/demo-clear-heart/commands"):
            self.assertEqual(self.client.post(path, headers=self.headers, json={}).status_code, 403)

    def test_unsafe_export_denied(self):
        self.assertEqual(self.client.get("/api/simulation/sessions/demo-green-field/export", headers=self.headers).status_code, 403)

    def test_malformed_and_large_body_and_time_acceleration(self):
        path = "/api/simulation/sessions/demo-green-field/control"
        self.assertEqual(self.client.post(path, headers=self.headers, content=b"x" * 17000).status_code, 413)
        self.assertEqual(self.client.post(path, headers=self.headers, json=[]).status_code, 422)
        for seconds in ({}, 600, True, "60"):
            self.assertEqual(self.client.post(path, headers=self.headers, json=self.body(operation="step", seconds=seconds)).status_code, 422)

    def test_budget_survives_restart_and_resets_by_time(self):
        store = self.app.state.service.store
        for _ in range(30):
            self.assertTrue(consume_budget(store, now=600))
        self.assertFalse(consume_budget(store, now=600))
        self.client.__exit__(None, None, None)
        self.open()
        self.assertFalse(consume_budget(self.app.state.service.store, now=600))
        self.assertTrue(consume_budget(self.app.state.service.store, now=660))

    def test_reset_and_idempotency_preserve_other_sessions(self):
        other = self.client.get("/api/sessions/demo-peace-united").json()
        body = self.body(operation="reset")
        path = "/api/simulation/sessions/demo-green-field/control"
        first = self.client.post(path, headers=self.headers, json=body)
        again = self.client.post(path, headers=self.headers, json=body)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json(), again.json())
        after = self.client.get("/api/sessions/demo-peace-united").json()
        self.assertEqual((other["run_id"], other["state_version"]), (after["run_id"], after["state_version"]))

    def test_illegal_transition_preserves_state(self):
        current = self.client.get("/api/sessions/demo-green-field").json()
        patient = next(p for p in current["patients"] if p["status"] == "waiting")
        response = self.client.post("/api/hospital/sessions/demo-green-field/commands", headers=self.headers,
            json=self.body(operation="finish_service", encounter_id=patient["encounter_id"]))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(current["state_version"], self.client.get("/api/sessions/demo-green-field").json()["state_version"])


if __name__ == "__main__":
    unittest.main()
