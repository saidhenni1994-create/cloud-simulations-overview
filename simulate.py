"""Deterministic cloud architecture exercises. No network or AWS credentials."""
import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


def forecast_cost(usage):
    """Evaluate caller-supplied quantities and rates without live pricing."""
    total = Decimal("0")
    for line in usage:
        try:
            quantity = Decimal(str(line["quantity"]))
            rate = Decimal(str(line["unit_rate"]))
            if any(not value.is_finite() or value < 0 for value in (quantity, rate)):
                raise ValueError("Expected finite, nonnegative quantity and unit rate")
        except (KeyError, InvalidOperation, TypeError) as exc:
            raise ValueError("Expected a quantity and unit rate per line") from exc
        total += quantity * rate
    return total


def vpn_route(preference, healthy):
    """Select the first available tunnel in the supplied routing preference."""
    return next((tunnel for tunnel in preference if tunnel in healthy), None)


def capacity_by_zone(instances, demand, capacity_per_instance):
    """Compare normal capacity with the loss of the largest availability zone."""
    if not instances or min(instances.values()) < 0 or min(demand, capacity_per_instance) < 0:
        raise ValueError("Provide nonnegative capacity and demand for at least one zone")
    normal = sum(instances.values()) * capacity_per_instance
    after_zone_loss = normal - max(instances.values()) * capacity_per_instance
    return {
        "normal_capacity": normal,
        "capacity_after_zone_loss": after_zone_loss,
        "demand": demand,
        "survives_zone_loss": after_zone_loss >= demand,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", type=Path)
    args = parser.parse_args()
    with args.scenario.open(encoding="utf-8") as source:
        scenario = json.load(source)
    baseline = forecast_cost(scenario["cost"]["baseline"])
    proposal = forecast_cost(scenario["cost"]["proposal"])
    preference = scenario["vpn"]["preference"]
    report = {
        "cost_model": {
            "baseline": str(baseline),
            "proposal": str(proposal),
            "difference": str(baseline - proposal),
        },
        "vpn_route": {
            "normal": vpn_route(preference, preference),
            "primary_down": vpn_route(preference, preference[1:]),
            "all_down": vpn_route(preference, []),
        },
        "availability_zones": capacity_by_zone(**scenario["capacity"]),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
