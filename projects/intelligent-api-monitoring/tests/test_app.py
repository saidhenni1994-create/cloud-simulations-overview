import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import SCENARIOS, create_app


class MonitoringTests(unittest.TestCase):
    def test_every_scenario_and_incident_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder, TestClient(create_app(Path(folder) / "monitor.db")) as client:
            for name in SCENARIOS:
                with self.subTest(name=name):
                    result = client.post(f"/api/scenarios/{name}").json()
                    self.assertEqual(result["outcome"], name)
                    self.assertGreaterEqual(result["attempts"], 1)
            self.assertEqual(client.post("/api/scenarios/external").status_code, 404)
            self.assertEqual(client.post("/api/scenarios/503").json()["attempts"], 2)
            rows = client.get("/api/report").json()["incidents"]
            self.assertEqual(len(rows), len(SCENARIOS))
            incident = rows[0]["id"]
            self.assertEqual(client.patch(f"/api/incidents/{incident}", json={"state": "acknowledged"}).status_code, 200)
            self.assertEqual(client.post("/api/recover").json()["outcome"], "healthy")
            self.assertEqual(client.patch(f"/api/incidents/{incident}", json={"state": "resolved"}).status_code, 200)
            report = client.get("/api/report").json()
            self.assertEqual([event["action"] for event in report["incidents"][0]["timeline"]],
                             ["detected", "acknowledged", "resolved"])
            self.assertGreater(report["availability_24h"], 0)
            self.assertIn('lab_probe_total{outcome="503"} 2', client.get("/metrics").text)

    def test_opt_in_recovery_only_resets_transient_fixture_and_preserves_ticket(self):
        with tempfile.TemporaryDirectory() as folder, TestClient(
            create_app(Path(folder) / "monitor.db", auto_recover_after=2)
        ) as client:
            self.assertFalse(client.post("/api/scenarios/401").json()["synthetic_reset"])
            self.assertFalse(client.post("/api/scenarios/401").json()["synthetic_reset"])
            self.assertFalse(client.post("/api/scenarios/503").json()["synthetic_reset"])
            self.assertTrue(client.post("/api/scenarios/503").json()["synthetic_reset"])
            self.assertEqual(client.get("/synthetic/health").status_code, 200)
            ticket = client.get("/api/report").json()["incidents"][0]
            self.assertEqual(ticket["state"], "open")
            self.assertEqual(ticket["timeline"][-1]["action"], "synthetic service reset")
