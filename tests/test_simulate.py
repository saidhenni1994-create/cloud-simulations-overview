import unittest
from decimal import Decimal

from simulate import capacity_by_zone, forecast_cost, vpn_route


class SimulationTests(unittest.TestCase):
    def test_cost_uses_decimal_and_rejects_invalid_rates(self):
        self.assertEqual(forecast_cost([{"quantity": 40, "unit_rate": "0.025"}]), Decimal("1"))
        for rate in ["-1", "NaN", "invalid"]:
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                forecast_cost([{"quantity": 10, "unit_rate": rate}])

    def test_failover_and_total_outage(self):
        self.assertEqual(vpn_route(["a", "b"], ["b"]), "b")
        self.assertIsNone(vpn_route(["a", "b"], []))

    def test_loss_of_largest_zone(self):
        self.assertEqual(capacity_by_zone({"a": 2, "b": 1}, 150, 100), {
            "normal_capacity": 300, "capacity_after_zone_loss": 100,
            "demand": 150, "survives_zone_loss": False,
        })
