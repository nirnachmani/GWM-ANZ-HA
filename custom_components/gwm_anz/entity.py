"""Base entities for GWM ANZ."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.exceptions import HomeAssistantError

from .api import GwmAnzApiError, GwmAnzAuthError
from .const import DOMAIN
from .status_codes import ENTITY_SOURCES

# Created for every vehicle. ``soc`` is here because it carries ``raw_items``.
ALWAYS_CREATED = frozenset({"soc", "command_status", "update_time", "acquisition_time", "last_refresh"})


def vehicle_value(vehicle: dict[str, Any] | None, key: str) -> Any:
    """Return a mapped value from a vehicle snapshot."""
    if not vehicle:
        return None
    if key in vehicle:
        return vehicle.get(key)
    for section in ("values", "timestamps", "climate", "capabilities", "remote_settings"):
        if isinstance(vehicle.get(section), dict) and key in vehicle[section]:
            return vehicle[section].get(key)
    return None


class GwmAnzEntity(CoordinatorEntity):
    """Base entity bound to one GWM ANZ vehicle."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, vin: str) -> None:
        super().__init__(coordinator)
        self.vin = vin

    @property
    def vehicle(self) -> dict[str, Any] | None:
        """Return the current vehicle snapshot."""
        return self.coordinator.vehicle(self.vin)

    @property
    def available(self) -> bool:
        """Return whether the entity has coordinator data for its vehicle."""
        return super().available and self.vehicle is not None

    @property
    def device_info(self) -> DeviceInfo:
        """Return stable device registry info."""
        vehicle = self.vehicle or {}
        ident = vehicle.get("encrypted_vin") or self.vin
        return DeviceInfo(
            identifiers={(DOMAIN, ident)},
            name=vehicle.get("name") or "GWM ANZ",
            manufacturer=vehicle.get("manufacturer") or "GWM",
            model=vehicle.get("model"),
            serial_number=vehicle.get("plain_vin") or vehicle.get("serial_number"),
        )

    @property
    def remote_commands_available(self) -> bool:
        """Return whether remote commands appear available for this vehicle."""
        vehicle = self.vehicle or {}
        capabilities = vehicle.get("capabilities") or {}
        if "remote_commands" in capabilities:
            return bool(capabilities.get("remote_commands"))
        return True


def setup_vehicle_entities(
    entry,
    async_add_entities,
    factory: Callable[[dict[str, Any]], Iterable[GwmAnzEntity]],
) -> None:
    """Add entities for all current and newly discovered vehicles."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    def add() -> None:
        entities: list[GwmAnzEntity] = []
        for vehicle in coordinator.vehicles:
            vin = vehicle.get("vin")
            if not vin or vin in known:
                continue
            known.add(vin)
            entities.extend(factory(vehicle))
        if entities:
            async_add_entities(entities)

    add()
    entry.async_on_unload(coordinator.async_add_listener(add))


def setup_telemetry_entities(
    hass,
    entry,
    async_add_entities,
    platform: str,
    descriptions: Iterable[Any],
    entity_class: Callable[..., GwmAnzEntity],
) -> None:
    """Add telemetry entities for the sources each vehicle reports.

    An entity is added once its source has been reported, now or in a later
    poll. An entity that is already in the entity registry is added in any case,
    so it survives an incomplete response, a reload and a restart.
    """
    coordinator = entry.runtime_data.coordinator
    registry = er.async_get(hass)
    offered: set[str] = set()

    def registered(unique_id: str) -> bool:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
        known = registry.async_get(entity_id) if entity_id else None
        return known is not None and known.config_entry_id == entry.entry_id

    def add() -> None:
        entities: list[GwmAnzEntity] = []
        for vehicle in coordinator.vehicles:
            vin = vehicle.get("vin")
            if not vin:
                continue
            observed = vehicle.get("observed_sources") or ()
            for description in descriptions:
                unique_id = f"{vin}_{description.key}"
                if unique_id in offered:
                    continue
                if (
                    description.key in ALWAYS_CREATED
                    or ENTITY_SOURCES[description.key] in observed
                    or registered(unique_id)
                ):
                    offered.add(unique_id)
                    entities.append(entity_class(coordinator, vin, description))
        if entities:
            async_add_entities(entities)

    add()
    entry.async_on_unload(coordinator.async_add_listener(add))


async def async_call_gwm_api(call):
    """Call the GWM API and raise translated Home Assistant errors."""
    try:
        return await call
    except GwmAnzAuthError as err:
        raise HomeAssistantError(f"GWM ANZ authentication failed: {err}") from err
    except GwmAnzApiError as err:
        raise HomeAssistantError(f"GWM ANZ request failed: {err}") from err
