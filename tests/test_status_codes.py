"""Decoding: the registry, the rules, and nothing lost against version 0.1.3."""
from __future__ import annotations

import json
from pathlib import Path
import re
from unittest.mock import patch

import pytest

from custom_components.gwm_anz import status_codes
from custom_components.gwm_anz.api import map_snapshot
from custom_components.gwm_anz.binary_sensor import DESCS
from custom_components.gwm_anz.entity import ALWAYS_CREATED
from custom_components.gwm_anz.sensor import SENSORS
from custom_components.gwm_anz.status_codes import ENTITY_SOURCES, STATUS_CODES, TOP_LEVEL_FIELDS

from .common import BASELINE_CASES, BASICS, CAPABILITIES, FIXTURES, PLAIN_VIN, REMOVE, VEHICLE, VIN, load, status
from .make_baseline import CLOCK

NEW_VALUES = {
    "door_driver_open", "door_front_passenger_open", "door_rear_left_open", "door_rear_right_open",
    "tailgate_open", "tailgate_door_open", "sunroof_position", "hybrid_system_active",
}
JUNK = [None, "", " ", "-", "--", "- -", "null", "None", "text", "nan", "inf", "1.0", "01", True, False, [], {"a": 1}]
WINDOWS = {
    "2210001": "window_front_left_open", "2210002": "window_front_right_open",
    "2210003": "window_rear_left_open", "2210004": "window_rear_right_open",
}
DOORS = {
    "2206002": "door_driver_open", "2206004": "door_front_passenger_open", "2206003": "door_rear_left_open",
    "2206005": "door_rear_right_open", "2206001": "tailgate_open", "2206040": "tailgate_door_open",
}


def snapshot(response):
    """Map a status response."""
    return map_snapshot(VEHICLE, response, BASICS, CAPABILITIES, VIN, PLAIN_VIN)


def value(key, code, raw):
    """Return one decoded value."""
    return snapshot(status("alpha_status", {code: raw}))["values"][key]


@pytest.mark.parametrize("case", BASELINE_CASES)
def test_nothing_lost_against_0_1_3(case):
    expected = json.loads((FIXTURES / "baseline_0_1_3.json").read_text(encoding="utf-8"))[case]
    with patch("time.time", return_value=CLOCK):
        result = json.loads(json.dumps(snapshot(BASELINE_CASES[case])))
    assert set(result) - set(expected) == {"observed_sources", "raw_hybrid_state"}
    assert set(result["values"]) - set(expected["values"]) == NEW_VALUES
    for key, old in expected.items():
        new = result[key]
        if key == "values":
            new = {name: new[name] for name in old}
        assert new == old, key


def test_registry_is_complete():
    alpha = {item["code"] for item in load("alpha_status")["items"]}
    tank = {item["code"] for item in load("tank_synthetic_status")["items"]}
    assert (len(alpha), len(tank), len(STATUS_CODES)) == (48, 35, 55)
    assert alpha | tank == set(STATUS_CODES)
    assert set(TOP_LEVEL_FIELDS) == {
        "hyEngSts", "acquisitionTime", "updateTime", "latitude", "longitude", "deviceId",
    }


def test_each_key_and_meaning_has_one_source():
    sources = list((STATUS_CODES | TOP_LEVEL_FIELDS).values())
    for attribute in ("keys", "entity_keys"):
        names = [key for source in sources for key in getattr(source, attribute)]
        assert len(names) == len(set(names))
    assert len({source.meaning for source in sources}) == len(sources)


def test_code_numbers_are_written_in_the_registry_only():
    folder = Path(status_codes.__file__).parent
    text = (folder / "status_codes.py").read_text(encoding="utf-8")
    written = re.findall(r'"(2\d{6})"', text)
    assert len(written) == len(set(written)) == 55
    for path in folder.glob("*.py"):
        if path.name != "status_codes.py":
            assert not re.findall(r'"2\d{6}"', path.read_text(encoding="utf-8")), path.name


def test_every_description_has_a_source():
    keys = {description.key for description in (*SENSORS, *DESCS)}
    assert keys == set(ENTITY_SOURCES) | ALWAYS_CREATED
    assert not set(ENTITY_SOURCES) & ALWAYS_CREATED


@pytest.mark.parametrize("code", DOORS)
def test_doors(code):
    key = DOORS[code]
    for raw, expected in [("0", False), ("1", True), (0, False), (1, True), ("2", None), (255, None), ("-1", None)]:
        assert value(key, code, raw) is expected
    for raw in (REMOVE, *JUNK):
        assert value(key, code, raw) is None


def test_each_door_code_moves_only_its_own_reading():
    closed = snapshot(status("alpha_status"))["values"]
    for code, key in DOORS.items():
        opened = snapshot(status("alpha_status", {code: "1"}))["values"]
        assert {name for name in closed if opened[name] != closed[name]} == {key}


def test_sunroof():
    for raw, expected in [("3", "closed"), ("8", "tilted"), ("6", "open"), (3, "closed"), ("0", None), ("7", None)]:
        assert value("sunroof_position", "2210005", raw) == expected
    for raw in (REMOVE, *JUNK):
        assert value("sunroof_position", "2210005", raw) is None


@pytest.mark.parametrize("code", WINDOWS)
def test_windows(code):
    key = WINDOWS[code]
    for raw, expected in [
        ("1", False), ("4", True), (1, False), (4, True), ("0", None), ("2", None), ("3", None), ("255", None),
    ]:
        assert value(key, code, raw) is expected
    for raw in (REMOVE, *JUNK):
        assert value(key, code, raw) is None


def test_lock():
    for raw, expected in [("0", True), ("1", False), (0, True), (1, False), ("2", None), ("255", None)]:
        assert value("locked", "2208001", raw) is expected
    for raw in (REMOVE, *JUNK):
        assert value("locked", "2208001", raw) is None


def test_hybrid_state():
    cases = [("0", False), ("1", True), (0, False), (1, True), ("2", None)]
    cases += [(raw, None) for raw in (REMOVE, *JUNK)]
    for raw, expected in cases:
        values = snapshot(status("alpha_status", hyEngSts=raw))["values"]
        assert values["engine_running"] is expected
        assert values["hybrid_system_active"] is expected


def test_charging_active():
    for raw, expected in [
        ("1", True), ("0", False), ("2", False), ("3", False), ("5", False), ("6", False), ("4", None), ("7", None),
    ]:
        assert value("charging_active", "2041142", raw) is expected
    for raw in (REMOVE, *JUNK):
        assert value("charging_active", "2041142", raw) is None


@pytest.mark.parametrize(
    ("model_id", "raw", "expected"),
    [
        (23853, "4", False),
        ("23853", 4, False),
        (23853, "7", None),
        (23840, "4", None),  # Cannon Alpha
        (None, "4", None),  # No explicit model ID, even if the request uses a fallback.
    ],
)
def test_charging_code_4_preserves_legacy_state_only_for_tank(model_id, raw, expected):
    vehicle = {key: value for key, value in VEHICLE.items() if key != "modelId"}
    if model_id is not None:
        vehicle["modelId"] = model_id
    response = status("tank_synthetic_status", {"2041142": raw, "2042082": "0", "2013022": "--"})
    values = map_snapshot(vehicle, response, BASICS, CAPABILITIES, VIN, PLAIN_VIN)["values"]
    assert values["charging_active"] is expected
    assert values["charging_status"] is None


def test_charge_mode():
    assert value("charge_mode", "2013023", "1") == "1"
    assert value("charge_mode", "2013023", 2) == "2"
    for raw in (REMOVE, None, "", " ", "-", "--", "- -", "null", "None"):
        assert value("charge_mode", "2013023", raw) is None


def test_numbers():
    for raw, expected in [("95", 95.0), (95, 95.0), ("95.5", 95.5), ("0", 0.0), ("-3", -3.0)]:
        assert value("soc", "2013021", raw) == expected
    for raw in (
        REMOVE, None, "", "-", "text", "nan", "inf", "-inf", "1e999",
        float("nan"), float("inf"), 10**400, True, False, [], {},
    ):
        assert value("soc", "2013021", raw) is None


def test_seat_and_steering_wheel_rule_is_unchanged():
    for raw, expected in [("0", False), ("-", False), ("", False), ("3", True), (2, True), ("text", None), (REMOVE, None)]:
        assert value("steering_wheel_active", "2060016", raw) is expected


@pytest.mark.parametrize(
    "code", ["2220001", "2220002", "2220003", "2220004", "2424001", "2424002", "2220018", "2220021"]
)
def test_each_seat_code_alone(code):
    assert value("seat_active", code, "3") is True
    assert value("seat_active", code, "-") is False
    assert value("seat_active", code, REMOVE) is None


@pytest.mark.parametrize("digits", [19, 4301])
def test_absurdly_long_number_is_unknown_and_harms_nothing_else(digits):
    long = "9" * digits
    codes = {code: long for code in STATUS_CODES if code not in ("2206003", "2013023")}
    values = snapshot(status("alpha_status", codes | {"2206003": "1"}, hyEngSts=long))["values"]
    assert values["door_rear_left_open"] is True
    for key in ("door_driver_open", "sunroof_position", "hybrid_system_active", "engine_running", "locked"):
        assert values[key] is None


@pytest.mark.parametrize("items", [None, REMOVE, {}, "text", 5, {"code": "2013021"}])
def test_list_missing_or_of_the_wrong_type(items):
    result = snapshot(status("alpha_status", items=items, hyEngSts=REMOVE))
    assert result["raw_items"] == {}
    assert all(reading is None for reading in result["values"].values())
    assert not set(result["observed_sources"]) & (set(STATUS_CODES) | {"hyEngSts"})


def test_broken_entries_are_skipped():
    good = status("alpha_status")
    broken = status("alpha_status", items=[None, "text", 5, [], {}, {"value": "1"}, {"code": None}, *good["items"]])
    assert snapshot(broken)["values"] == snapshot(good)["values"]
    assert snapshot(broken)["raw_items"] == snapshot(good)["raw_items"]


def test_observed_sources():
    response = status("alpha_status", {"2013021": "-", "2206002": REMOVE, "2206003": "255", "9999999": "1"})
    observed = snapshot(response)["observed_sources"]
    assert {"2206003", "hyEngSts"} <= set(observed)
    assert not {"2013021", "2206002", "9999999"} & set(observed)
    assert observed == sorted(observed)
