"""The diagnostics download must be safe to attach to a public issue."""
from __future__ import annotations

import json

from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from .common import ACCOUNT, PLAIN_VIN, REMOVE, VEHICLE, VIN, VIN_2, status

PLANTED = "PLANTED-SECRET"


async def setup(hass, entry):
    """Set the integration and the download up."""
    assert await async_setup_component(hass, "diagnostics", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_nothing_private_gets_out(hass, hass_client, cloud, entry):
    cloud.vehicles = [
        {
            **VEHICLE,
            "modelId": "555555",
            "vehicleNick": PLANTED,
            "appShowSeriesName": PLANTED,
            "modelName": {"nested": [PLANTED, {PLANTED: PLANTED}]},
            f"key-{PLANTED}": "x",
        }
    ]
    cloud.status[VIN] = status(
        "alpha_status",
        {
            "9999999": "123456",
            "9999998": PLANTED,
            f"code-{PLANTED}": "1",
            "2013021": PLANTED,
            "2206002": {"nested": PLANTED},
            "2210001": "000123",
        },
        deviceId=PLANTED,
        latitude="-33.123457",
        longitude="151.765432",
        unexpected=PLANTED,
        hyEngSts=PLANTED,
    )
    cloud.status[VIN]["items"][0]["unit"] = PLANTED
    await setup(hass, entry)
    await entry.runtime_data.coordinator.async_record_command(VIN, f"queued {PLANTED}")
    text = json.dumps(await get_diagnostics_for_config_entry(hass, hass_client, entry))
    for secret in (
        PLANTED, "123456", "000123", "33.1234", "151.7654", "555555", VIN, PLAIN_VIN, ACCOUNT, "example.invalid",
        "testdeviceid0001", "test-password", "test-access-token", "test-refresh-token", "Test type",
    ):
        assert secret not in text, secret


@pytest.mark.parametrize("raw", [f"{PLANTED}@example.invalid", "987654", 987654, {"nested": PLANTED}, [PLANTED]])
async def test_charge_mode_shows_only_its_type(hass, hass_client, cloud, entry, raw):
    cloud.status[VIN] = status("tank_synthetic_status", {"2013023": raw})
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert PLANTED not in json.dumps(result)
    assert "987654" not in json.dumps(result)
    assert set(result["vehicles"][0]["codes"]["2013023"]) == {"meaning", "reported", "type"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", {"unexplained_value": 0}),
        (2, {"unexplained_value": 2}),
        ("007", {"unexplained_value": 7}),
        ("999", {"unexplained_value": 999}),
        ("1000", {"type": "number"}),
        ("000123", {"type": "number"}),
        ("+5", {"type": "number"}),
        ("-5", {"type": "number"}),
        ("2.5", {"type": "number"}),
        (True, {"type": "text"}),
        ("text", {"type": "text"}),
    ],
)
async def test_unexplained_window_value(hass, hass_client, cloud, entry, raw, expected):
    cloud.status[VIN] = status("alpha_status", {"2210001": raw})
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    code = result["vehicles"][0]["codes"]["2210001"]
    assert code == {"meaning": "Front left window", "reported": True, **expected}


async def test_absurdly_long_number(hass, hass_client, cloud, entry):
    long = "9" * 4301
    cloud.status[VIN] = status("alpha_status", {"2102001": long, "2206002": long, "9999999": long}, hyEngSts=long)
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert "9" * 20 not in json.dumps(result)
    vehicle = result["vehicles"][0]
    assert "unexplained_value" not in vehicle["codes"]["2102001"]
    assert vehicle["codes"]["2013021"]["reading"] == 80.0


async def test_contents(hass, hass_client, cloud, entry):
    cloud.vehicles = [dict(VEHICLE), {**VEHICLE, "vin": VIN_2}]
    cloud.status[VIN] = status(
        "alpha_status", {"9999999": "1", "9999998": "-", "odd": "1", "2206003": REMOVE}, hyEngSts="2"
    )
    cloud.status[VIN_2] = status("tank_synthetic_status")
    await setup(hass, entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert set(result) == {"vehicles"}
    first, second = result["vehicles"]
    assert (first["vehicle"], second["vehicle"]) == (1, 2)
    assert set(first) == {"vehicle", "timestamps", "hybrid_state", "codes", "unknown_codes", "other_unknown_entries"}
    assert first["timestamps"]["acquisition_time"] == "2026-09-21T14:13:20+00:00"
    assert first["hybrid_state"] == {"meaning": "Hybrid system state", "reported": True, "unexplained_value": 2}
    assert first["codes"]["2013021"] == {"meaning": "Battery level", "reported": True, "reading": 80.0}
    assert first["codes"]["2210005"] == {"meaning": "Sunroof", "reported": True, "reading": "closed"}
    assert first["codes"]["2102001"]["unexplained_value"] == 0
    assert first["codes"]["2206003"] == {"meaning": "Rear left door", "reported": False}
    assert first["unknown_codes"] == {"9999998": "no value", "9999999": "number"}
    assert first["other_unknown_entries"] == 1
    assert len(first["codes"]) == len(second["codes"]) == 55


async def test_download_after_unload(hass, hass_client, cloud, entry):
    await setup(hass, entry)
    loaded = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert len(loaded["vehicles"]) == 1
    polls = len(cloud.requests)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await get_diagnostics_for_config_entry(hass, hass_client, entry) == {"vehicles": []}
    assert len(cloud.requests) == polls


async def test_a_request_is_not_shown_as_a_reading(hass, hass_client, cloud, entry):
    await setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    coordinator.set_optimistic_value(VIN, "engine_running", True)
    coordinator.set_optimistic_value(VIN, "ac_active", True)
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    vehicle = result["vehicles"][0]
    assert vehicle["hybrid_state"]["reading"] is False
    assert vehicle["codes"]["2202001"]["reading"] is False
