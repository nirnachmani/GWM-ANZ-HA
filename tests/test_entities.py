"""Discovery, retention and states inside a running Home Assistant."""
from __future__ import annotations

import json
from pathlib import Path

from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gwm_anz.binary_sensor import DESCS
from custom_components.gwm_anz.const import DOMAIN
from custom_components.gwm_anz.entity import ALWAYS_CREATED
from custom_components.gwm_anz.sensor import SENSORS

from .common import FIXTURES, REMOVE, VEHICLE, VIN, VIN_2, status

CHARGING_SENSORS = {"charging_status", "remaining_charging_time_min", "charge_mode"}
CHARGING_BINARY = {"charging_active", "charge_plug_connected"}
DOORS = {
    "door_driver_open", "door_front_passenger_open", "door_rear_left_open", "door_rear_right_open",
    "tailgate_open", "tailgate_door_open",
}


async def setup(hass, entry):
    """Set the integration up."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def poll(hass, entry):
    """Run one poll."""
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def keys(hass, platform, vin=VIN):
    """Return the registered keys of one vehicle."""
    return {
        item.unique_id.removeprefix(f"{vin}_")
        for item in er.async_get(hass).entities.values()
        if item.platform == DOMAIN and item.domain == platform and item.unique_id.startswith(f"{vin}_")
    }


def entity_id(hass, platform, key, vin=VIN):
    """Return an entity id, or None."""
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{vin}_{key}")


def state(hass, platform, key, vin=VIN):
    """Return the state of an entity."""
    return hass.states.get(entity_id(hass, platform, key, vin)).state


def describe(hass):
    """Return what Home Assistant registered, for a comparison between versions."""
    result = {}
    for item in er.async_get(hass).entities.values():
        if item.platform == DOMAIN:
            shown = hass.states.get(item.entity_id)
            result[f"{item.domain} {item.unique_id}"] = {
                "entity_id": item.entity_id,
                "name": item.original_name,
                "device_class": item.original_device_class,
                "unit": item.unit_of_measurement,
                "category": item.entity_category,
                "capabilities": item.capabilities and dict(item.capabilities),
                "features": item.supported_features,
                "disabled": item.disabled_by,
                # The time of the poll differs from run to run.
                "state": shown.state if shown and not item.unique_id.endswith("last_refresh") else None,
                "attributes": sorted(shown.attributes) if shown else None,
            }
    return result


async def call(hass, domain, service, entity, **data):
    """Call a service on an entity."""
    await hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)
    await hass.async_block_till_done()


async def test_new_alpha_installation(hass, cloud, entry):
    await setup(hass, entry)
    assert keys(hass, "sensor") == {item.key for item in SENSORS} - CHARGING_SENSORS
    assert keys(hass, "binary_sensor") == {item.key for item in DESCS} - CHARGING_BINARY
    assert (len(keys(hass, "sensor")), len(keys(hass, "binary_sensor"))) == (18, 13)
    assert state(hass, "binary_sensor", "door_driver_open") == "off"
    assert state(hass, "binary_sensor", "hybrid_system_active") == "off"
    assert state(hass, "sensor", "sunroof_position") == "closed"
    assert cloud.requests == ["vehicles", "status", "basics", "capabilities"]


async def test_new_tank_installation(hass, cloud, entry):
    cloud.status[VIN] = status("tank_synthetic_status")
    await setup(hass, entry)
    assert keys(hass, "sensor") == {item.key for item in SENSORS} - {"sunroof_position"}
    assert keys(hass, "binary_sensor") == {item.key for item in DESCS} - DOORS
    assert state(hass, "sensor", "charging_status") == "disconnected"


async def test_empty_response_creates_only_the_fixed_entities(hass, cloud, entry):
    cloud.status[VIN] = status("alpha_status", items=[], hyEngSts=REMOVE)
    await setup(hass, entry)
    assert keys(hass, "sensor") == ALWAYS_CREATED
    assert keys(hass, "binary_sensor") == set()
    assert hass.states.get(entity_id(hass, "sensor", "soc")).attributes["raw_items"] == {}


async def test_existing_installation_keeps_everything(hass, cloud, entry):
    """Registry as 0.1.3 left it: every old entity, two renamed, one disabled."""
    registry = er.async_get(hass)
    old = [("sensor", item.key) for item in SENSORS if item.key != "sunroof_position"]
    old += [("binary_sensor", item.key) for item in DESCS if item.key not in DOORS | {"hybrid_system_active"}]
    assert len(old) == 28
    before = {}
    for platform, key in old:
        item = registry.async_get_or_create(
            platform, DOMAIN, f"{VIN}_{key}", config_entry=entry, suggested_object_id=f"old_{key}",
            disabled_by=er.RegistryEntryDisabler.USER if key == "charge_mode" else None,
        )
        before[key] = item.entity_id
    registry.async_update_entity(before["charging_status"], name="My charging")
    before["range_km"] = registry.async_update_entity(before["range_km"], new_entity_id="sensor.my_range").entity_id

    await setup(hass, entry)

    for platform, key in old:
        item = registry.async_get(entity_id(hass, platform, key))
        assert item.entity_id == before[key]
        if key == "charge_mode":
            assert item.disabled_by is er.RegistryEntryDisabler.USER
            assert hass.states.get(item.entity_id) is None
        else:
            assert hass.states.get(item.entity_id) is not None
    assert registry.async_get(before["charging_status"]).name == "My charging"
    for key in ("charging_status", "remaining_charging_time_min", "charging_active", "charge_plug_connected"):
        assert hass.states.get(before[key]).state == "unknown"
    assert len(keys(hass, "sensor")) + len(keys(hass, "binary_sensor")) == 28 + 8


async def test_another_entrys_registration_is_not_a_reason(hass, cloud, entry):
    registry = er.async_get(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id="other", disabled_by=ConfigEntryDisabler.USER)
    other.add_to_hass(hass)
    item = registry.async_get_or_create("sensor", DOMAIN, f"{VIN}_charging_status", config_entry=other)
    await setup(hass, entry)
    assert registry.async_get(item.entity_id).config_entry_id == other.entry_id
    assert hass.states.get(item.entity_id) is None


async def test_source_that_arrives_on_the_third_poll(hass, cloud, entry, caplog):
    cloud.status[VIN] = status("alpha_status", {"2206002": REMOVE})
    await setup(hass, entry)
    await poll(hass, entry)
    assert entity_id(hass, "binary_sensor", "door_driver_open") is None
    cloud.status[VIN] = status("alpha_status", {"2206002": "1"})
    await poll(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "on"
    count = len(hass.states.async_all())
    await poll(hass, entry)
    await poll(hass, entry)
    assert len(hass.states.async_all()) == count
    assert "does not generate unique IDs" not in caplog.text


async def test_incomplete_response_reload_and_recovery(hass, cloud, entry):
    await setup(hass, entry)
    affected = [
        ("binary_sensor", "door_driver_open"), ("sensor", "sunroof_position"),
        ("sensor", "soc"), ("binary_sensor", "hybrid_system_active"),
    ]
    cloud.status[VIN] = status(
        "alpha_status", {"2206002": REMOVE, "2210005": REMOVE, "2013021": REMOVE}, hyEngSts=REMOVE
    )
    await poll(hass, entry)
    assert [state(hass, *item) for item in affected] == ["unknown"] * 4
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, *affected[0]) == "unavailable"
    await setup(hass, entry)
    assert [state(hass, *item) for item in affected] == ["unknown"] * 4
    cloud.status[VIN] = status("alpha_status", {"2206002": "1"})
    await poll(hass, entry)
    assert [state(hass, *item) for item in affected] == ["on", "closed", "80.0", "off"]


async def test_restart_with_the_source_missing(hass, cloud, entry):
    """First start after a restart: the registry knows the entity, the response does not."""
    er.async_get(hass).async_get_or_create("binary_sensor", DOMAIN, f"{VIN}_door_driver_open", config_entry=entry)
    cloud.status[VIN] = status("alpha_status", {"2206002": REMOVE})
    await setup(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "unknown"


async def test_no_registration_means_ordinary_discovery(hass, cloud, entry):
    cloud.status[VIN] = status("tank_synthetic_status")
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    er.async_get(hass).async_remove(entity_id(hass, "sensor", "charge_mode"))
    cloud.status[VIN] = status("tank_synthetic_status", {"2013023": REMOVE})
    await setup(hass, entry)
    assert entity_id(hass, "sensor", "charge_mode") is None
    cloud.status[VIN] = status("tank_synthetic_status")
    await poll(hass, entry)
    assert state(hass, "sensor", "charge_mode") == "1"


async def test_unload_stops_discovery(hass, cloud, entry):
    await setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    assert coordinator._listeners
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not coordinator._listeners


async def test_entities_are_the_same_as_in_0_1_3(hass, cloud, entry):
    """Identifiers, names, classes, units, options and states, on every platform."""
    expected = json.loads((FIXTURES / "entities_0_1_3.json").read_text(encoding="utf-8"))
    cloud.status[VIN] = status("tank_synthetic_status")
    await setup(hass, entry)
    result = json.loads(json.dumps(describe(hass)))
    assert {key: result[key] for key in expected} == expected
    assert set(result) - set(expected) == {f"binary_sensor {VIN}_hybrid_system_active"}


async def test_failed_poll_makes_entities_unavailable(hass, cloud, entry):
    await setup(hass, entry)
    cloud.fail = True
    await poll(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "unavailable"
    cloud.fail = False
    await poll(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "off"


async def test_response_that_is_not_an_object_fails_the_poll(hass, cloud, entry):
    await setup(hass, entry)
    cloud.status[VIN] = None
    await poll(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "unavailable"


async def test_two_vehicles(hass, cloud, entry):
    first, second = dict(VEHICLE), {**VEHICLE, "vin": VIN_2, "vinCode": "TESTVIN0000000002"}
    cloud.vehicles = [first, second]
    cloud.status[VIN] = status("alpha_status", {"2206002": "1"})
    cloud.status[VIN_2] = status("tank_synthetic_status", {"2042082": "1"})
    await setup(hass, entry)

    def check():
        assert state(hass, "binary_sensor", "door_driver_open") == "on"
        assert entity_id(hass, "binary_sensor", "door_driver_open", VIN_2) is None
        assert state(hass, "binary_sensor", "charge_plug_connected", VIN_2) == "on"
        assert entity_id(hass, "binary_sensor", "charge_plug_connected") is None

    check()
    count = len(hass.states.async_all())
    cloud.vehicles = [second, first]
    await poll(hass, entry)
    check()
    cloud.vehicles = [second]
    await poll(hass, entry)
    assert state(hass, "binary_sensor", "door_driver_open") == "unavailable"
    assert state(hass, "binary_sensor", "charge_plug_connected", VIN_2) == "on"
    cloud.vehicles = [first, second]
    await poll(hass, entry)
    check()
    assert len(hass.states.async_all()) == count


async def test_start_request_never_reaches_the_hybrid_sensor(hass, cloud, entry):
    er.async_get(hass).async_get_or_create("binary_sensor", DOMAIN, f"{VIN}_hybrid_system_active", config_entry=entry)
    cloud.status[VIN] = status("alpha_status", hyEngSts=REMOVE)
    await setup(hass, entry)
    switch = entity_id(hass, "switch", "start_vehicle")
    assert hass.states.get(switch).state == "unknown"
    for service, shown in (("turn_on", "on"), ("turn_off", "off")):
        await call(hass, "switch", service, switch)
        assert hass.states.get(switch).state == shown
        assert state(hass, "binary_sensor", "hybrid_system_active") == "unknown"
        await poll(hass, entry)  # the result is still pending
        assert hass.states.get(switch).state == shown
        assert state(hass, "binary_sensor", "hybrid_system_active") == "unknown"
    cloud.command_result = [{"hwCommandId": "seq", "resultCode": "0", "resultMsg": "Success"}]
    await poll(hass, entry)
    await poll(hass, entry)
    assert hass.states.get(switch).state == "unknown"


async def test_start_switch_shows_the_reported_state(hass, cloud, entry):
    await setup(hass, entry)
    assert state(hass, "switch", "start_vehicle") == "off"
    for raw, shown in (("1", "on"), ("2", "unknown"), ("0", "off")):
        cloud.status[VIN] = status("alpha_status", hyEngSts=raw)
        await poll(hass, entry)
        assert state(hass, "switch", "start_vehicle") == shown
        assert state(hass, "binary_sensor", "hybrid_system_active") == shown


async def test_requests_create_no_entity(hass, cloud, entry):
    cloud.status[VIN] = status("alpha_status", {"2202001": REMOVE})
    await setup(hass, entry)
    coordinator = entry.runtime_data.coordinator
    await call(hass, "climate", "set_hvac_mode", entity_id(hass, "climate", "climate"), hvac_mode="auto")
    coordinator.set_optimistic_value(VIN, "charging_active", True)
    await poll(hass, entry)
    values = coordinator.vehicle(VIN)["values"]
    assert values["ac_active"] is True
    assert values["charging_active"] is True
    assert state(hass, "climate", "climate") == "auto"
    assert entity_id(hass, "binary_sensor", "ac_active") is None
    assert entity_id(hass, "binary_sensor", "charging_active") is None


async def test_existing_displays_still_show_a_request(hass, cloud, entry):
    cloud.status[VIN] = status("tank_synthetic_status", {"2042082": "1"})
    await setup(hass, entry)
    await call(hass, "switch", "turn_on", entity_id(hass, "switch", "charging"))
    assert state(hass, "switch", "charging") == "on"
    assert state(hass, "binary_sensor", "charging_active") == "on"
    await call(hass, "climate", "set_hvac_mode", entity_id(hass, "climate", "climate"), hvac_mode="auto")
    assert state(hass, "climate", "climate") == "auto"
    assert state(hass, "binary_sensor", "ac_active") == "on"


async def test_charging_switch_still_needs_the_plug(hass, cloud, entry):
    cloud.status[VIN] = status("tank_synthetic_status", {"2041142": "1"})
    await setup(hass, entry)
    assert state(hass, "switch", "charging") == "unavailable"
    cloud.status[VIN] = status("tank_synthetic_status", {"2041142": "1", "2042082": "1"})
    await poll(hass, entry)
    assert state(hass, "switch", "charging") == "on"


async def test_lock_and_lock_sensor(hass, cloud, entry):
    await setup(hass, entry)
    for raw, lock, sensor in (
        ("0", "locked", "off"), ("1", "unlocked", "on"), ("2", "unknown", "unknown"), (REMOVE, "unknown", "unknown"),
    ):
        cloud.status[VIN] = status("alpha_status", {"2208001": raw})
        await poll(hass, entry)
        assert state(hass, "lock", "door_lock") == lock
        assert state(hass, "binary_sensor", "lock_open") == sensor
    cloud.status[VIN] = status("alpha_status")
    cloud.capabilities = None
    await poll(hass, entry)
    assert state(hass, "lock", "door_lock") == "unavailable"
    assert state(hass, "binary_sensor", "lock_open") == "off"
    assert state(hass, "binary_sensor", "hybrid_system_active") == "off"


async def test_raw_items_keep_their_shape(hass, cloud, entry):
    cloud.status[VIN] = status("alpha_status", {"9999999": "7"})
    await setup(hass, entry)
    attributes = hass.states.get(entity_id(hass, "sensor", "soc")).attributes
    assert len(attributes["raw_items"]) == 49
    assert attributes["raw_items"]["9999999"] == {"value": "7", "unit": None}
    assert attributes["encrypted_vin"] == VIN


def test_entity_names_and_sunroof_state_names():
    path = Path(__file__).parent.parent / "custom_components/gwm_anz/translations/en.json"
    names = json.loads(path.read_text(encoding="utf-8"))["entity"]
    for platform, descriptions in (("sensor", SENSORS), ("binary_sensor", DESCS)):
        assert {item.translation_key for item in descriptions} == set(names[platform])
        assert all(item["name"].strip() for item in names[platform].values())
    sunroof = next(item for item in SENSORS if item.key == "sunroof_position")
    states = names["sensor"]["sunroof_position"]["state"]
    assert set(states) == set(sunroof.options)
    assert all(label.strip() for label in states.values())
