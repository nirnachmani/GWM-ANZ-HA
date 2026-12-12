"""Shared test inputs. All identifiers, names and coordinates are invented."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures"
VIN = "TESTENCRYPTEDVIN0001"
VIN_2 = "TESTENCRYPTEDVIN0002"
PLAIN_VIN = "TESTVIN0000000001"
ACCOUNT = "driver@example.invalid"
REMOVE = object()

VEHICLE = {
    "vin": VIN,
    "vinCode": PLAIN_VIN,
    "modelId": "99999",
    "modelName": "Test model",
    "vtype": "Test type",
    "brandName": "GWM",
    "appShowSeriesName": "Test vehicle",
}
BASICS = {
    "config": {
        "airConditionerTemperature": "22",
        "airConditionerTime": "900",
        "seatHeatingType": "1",
        "seatHeatingControlTime": "300",
        "leftFrontSeat": "2",
        "engineStatusTime": "600",
    }
}
CAPABILITIES = [{"code": "1"}]


def load(name: str) -> dict[str, Any]:
    """Return a status response fixture."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def status(name: str, codes: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    """Return a status response with some codes or top-level fields changed."""
    result = deepcopy(load(name))
    for code, value in (codes or {}).items():
        result["items"] = [item for item in result["items"] if item["code"] != code]
        if value is not REMOVE:
            result["items"].append({"code": code, "value": value, "unit": None})
    for key, value in fields.items():
        if value is REMOVE:
            result.pop(key, None)
        else:
            result[key] = value
    return result


# Valid inputs whose result must not differ from version 0.1.3.
BASELINE_CASES: dict[str, dict[str, Any]] = {
    "alpha_off": status("alpha_status"),
    "alpha_ready_open": status(
        "alpha_status",
        {
            "2202001": "1", "2208001": "1", "2210001": "4", "2210002": "4", "2210003": "4", "2210004": "4",
            "2206002": "1", "2210005": "6", "2220002": "3", "2078020": "1",
        },
        hyEngSts="1",
    ),
    "alpha_numbers": status("alpha_status", {"2013021": 80, "2208001": 1, "2210001": 1, "2202001": 1}, hyEngSts=1),
    "tank_unplugged": status("tank_synthetic_status"),
    "tank_plugged": status("tank_synthetic_status", {"2042082": "1"}),
    "tank_charging": status("tank_synthetic_status", {"2042082": "1", "2041142": "1", "2013022": "125"}),
    "tank_awaiting_2": status("tank_synthetic_status", {"2042082": "1", "2041142": "2"}),
    "tank_awaiting_3": status("tank_synthetic_status", {"2042082": "1", "2041142": "3"}),
    "tank_waiting_for_power": status("tank_synthetic_status", {"2042082": "1", "2041142": "5"}),
    "tank_error": status("tank_synthetic_status", {"2042082": "1", "2041142": "6"}),
    "tank_comfort": status(
        "tank_synthetic_status",
        {"2060016": "1", "2222001": "1", "2210032": "1", "2424001": "2", "2220018": "-"},
        hyEngSts="1",
    ),
    "empty": status("alpha_status", items=[], hyEngSts=None),
}
