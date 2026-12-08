import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app


class BookingTests(unittest.TestCase):
    def test_roles_booking_collision_and_reminder_dispatch(self):
        with tempfile.TemporaryDirectory() as folder, TestClient(
            create_app(Path(folder) / "bookings.db", {"admin": "a", "receptionist": "r"})
        ) as client:
            def access(role, password):
                response = client.post("/api/login", json={"role": role, "password": password})
                return {"Authorization": "Bearer " + response.json()["token"]}

            self.assertEqual(client.get("/api/bookings").status_code, 401)
            self.assertEqual(client.post("/api/login", json={"role": "admin", "password": "bad"}).status_code, 401)
            admin = access("admin", "a")
            reception = access("receptionist", "r")
            self.assertEqual(client.get("/api/report", headers=reception).status_code, 403)
            slot = datetime.fromtimestamp((int(time.time()) // 1800 + 1) * 1800, timezone.utc).isoformat()
            payload = {"slot": slot, "patient": "Patient-A", "provider": "Clinic-1"}
            booked = client.post("/api/bookings", json=payload, headers=reception)
            self.assertEqual(booked.status_code, 201)
            self.assertEqual(client.post("/api/bookings", json=payload, headers=reception).status_code, 409)
            self.assertIn("future", client.post("/api/reception", json={"intent": "book"}, headers=reception).json()["reply"])
            self.assertEqual(client.post("/api/notifications/dispatch", headers=admin).json()["simulated_deliveries"], 2)
            self.assertEqual(client.post("/api/notifications/dispatch", headers=admin).json()["simulated_deliveries"], 0)
            self.assertEqual(client.delete("/api/bookings/" + str(booked.json()["id"]), headers=reception).status_code, 200)
            self.assertEqual(client.post("/api/bookings", json=payload, headers=reception).status_code, 201)
            self.assertEqual(client.get("/api/report", headers=admin).json()["bookings"], {"booked": 1, "cancelled": 1})
