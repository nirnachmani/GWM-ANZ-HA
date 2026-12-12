"""Shared registry of GWM status sources: what each code means and how it is read.

This is the only place where a status code number is written down. A source is
either a numeric code from the ``items`` list of ``getLastStatus`` or the name
of a top-level field in the same response.

A value that is missing, or that nobody has explained yet, always decodes to
``None`` (unknown). To support a newly confirmed value or code, add it here.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import math
import re
from typing import Any

_NO_VALUE_TEXT = {"", "-", "--", "- -", "null", "None"}
# No status value is anywhere near this long; Python refuses to convert thousands of digits.
_WHOLE_NUMBER = re.compile(r"0|-?[1-9][0-9]{0,17}")


def is_no_value(value: Any) -> bool:
    """Return whether the cloud sent nothing, or a marker that stands for nothing."""
    return value is None or (isinstance(value, str) and value.strip() in _NO_VALUE_TEXT)


def whole_number(value: Any) -> int | None:
    """Return an integer, or text that is one. True and False do not count."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and _WHOLE_NUMBER.fullmatch(value):
        return int(value)
    return None


def finite_number(value: Any) -> float | None:
    """Return a finite number. True and False do not count."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def plain_text(value: Any) -> str | None:
    """Return any value except a no-value marker as text."""
    return None if is_no_value(value) else str(value)


def level_on(value: Any) -> bool | None:
    """Return whether a seat or steering-wheel level is on (non-zero).

    Invalid markers ("-", "--", "- -", empty) mean off here, mirroring the app's
    ``checkValueZero``. ``None`` means the code is absent (state unknown).
    """
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "0", "-", "--", "- -", "off", "false", "null", "None"):
        return False
    try:
        return float(text) != 0
    except ValueError:
        return None


@dataclass(frozen=True)
class Listed:
    """Decoder for a source whose values form a list; any other value is unknown."""

    states: Mapping[int, Any]

    def __call__(self, value: Any) -> Any:
        """Return the state for a listed value."""
        number = whole_number(value)
        return None if number is None else self.states.get(number)


OFF_ON = Listed({0: False, 1: True})
WINDOW_OPEN = Listed({1: False, 4: True})
# Meaning known, but only one value has been seen, so no value is explained yet.
NOT_EXPLAINED = Listed({})


@dataclass(frozen=True)
class Source:
    """One status source."""

    meaning: str
    decode: Callable[[Any], Any] | None = None
    # Keys in the snapshot's ``values`` that receive the decoded reading.
    keys: tuple[str, ...] = ()
    # Sensor and binary sensor keys that exist because this source is reported.
    # ``None`` means: the same as ``keys``.
    entities: tuple[str, ...] | None = None

    @property
    def entity_keys(self) -> tuple[str, ...]:
        """Return the entity keys this source makes appear."""
        return self.keys if self.entities is None else self.entities


CHARGING_CODE = "2041142"
PLUG_CODE = "2042082"
HYBRID_STATE_FIELD = "hyEngSts"

# Live seat states (getLastStatus / MQTT dde-status): "0" = off, level 1-9 = on.
# They are NOT the staged config (leftFrontSeat etc.), which holds the
# remembered *preset* level. Together they give ``seat_active``.
SEAT_CODES: dict[str, Source] = {
    "2220001": Source("Front right seat heating", level_on),
    "2220002": Source("Front left seat heating", level_on),
    "2220003": Source("Front right seat ventilation", level_on),
    "2220004": Source("Front left seat ventilation", level_on),
    "2424001": Source("Rear seat heating 1", level_on),
    "2424002": Source("Rear seat heating 2", level_on),
    "2220018": Source("Rear seat ventilation 1", level_on),
    "2220021": Source("Rear seat ventilation 2", level_on),
}

STATUS_CODES: dict[str, Source] = {
    # Battery, fuel and charging. ``soc`` is always created, see entity.py.
    "2013021": Source("Battery level", finite_number, ("soc",), ()),
    "2011501": Source("Electric range", finite_number, ("range_km",)),
    "2011007": Source("Fuel range", finite_number, ("fuel_range_km",)),
    "2017002": Source("Remaining fuel", finite_number, ("fuel_amount_l",)),
    "2013022": Source("Remaining charging time", finite_number, ("remaining_charging_time_min",)),
    "2013023": Source("Charge mode", plain_text, ("charge_mode",)),
    CHARGING_CODE: Source(
        "Charging state",
        Listed({0: False, 1: True, 2: False, 3: False, 5: False, 6: False}),
        ("charging_active",),
        ("charging_active", "charging_status"),
    ),
    PLUG_CODE: Source("Charge plug", OFF_ON, ("charge_plug_connected",)),
    "2103010": Source("Odometer", finite_number, ("odometer_km",)),
    # Tires.
    "2101001": Source("Front left tire pressure", finite_number, ("tire_pressure_front_left_kpa",)),
    "2101002": Source("Front right tire pressure", finite_number, ("tire_pressure_front_right_kpa",)),
    "2101003": Source("Rear left tire pressure", finite_number, ("tire_pressure_rear_left_kpa",)),
    "2101004": Source("Rear right tire pressure", finite_number, ("tire_pressure_rear_right_kpa",)),
    "2101005": Source("Front left tire temperature", finite_number, ("tire_temperature_front_left_c",)),
    "2101006": Source("Front right tire temperature", finite_number, ("tire_temperature_front_right_c",)),
    "2101007": Source("Rear left tire temperature", finite_number, ("tire_temperature_rear_left_c",)),
    "2101008": Source("Rear right tire temperature", finite_number, ("tire_temperature_rear_right_c",)),
    "2102001": Source("Front left tire pressure warning", NOT_EXPLAINED),
    "2102002": Source("Front right tire pressure warning", NOT_EXPLAINED),
    "2102003": Source("Rear left tire pressure warning", NOT_EXPLAINED),
    "2102004": Source("Rear right tire pressure warning", NOT_EXPLAINED),
    "2102007": Source("Front left tire temperature warning", NOT_EXPLAINED),
    "2102008": Source("Front right tire temperature warning", NOT_EXPLAINED),
    "2102009": Source("Rear left tire temperature warning", NOT_EXPLAINED),
    "2102010": Source("Rear right tire temperature warning", NOT_EXPLAINED),
    # Lock and openings. Door, tailgate and sunroof values confirmed on a Cannon Alpha.
    "2208001": Source("Door lock", Listed({0: True, 1: False}), ("locked",), ("lock_open",)),
    "2206001": Source("Tailgate", OFF_ON, ("tailgate_open",)),
    "2206002": Source("Driver door", OFF_ON, ("door_driver_open",)),
    "2206003": Source("Rear left door", OFF_ON, ("door_rear_left_open",)),
    "2206004": Source("Front passenger door", OFF_ON, ("door_front_passenger_open",)),
    "2206005": Source("Rear right door", OFF_ON, ("door_rear_right_open",)),
    "2206040": Source("Tailgate door", OFF_ON, ("tailgate_door_open",)),
    "2210001": Source("Front left window", WINDOW_OPEN, ("window_front_left_open",)),
    "2210002": Source("Front right window", WINDOW_OPEN, ("window_front_right_open",)),
    "2210003": Source("Rear left window", WINDOW_OPEN, ("window_rear_left_open",)),
    "2210004": Source("Rear right window", WINDOW_OPEN, ("window_rear_right_open",)),
    "2210005": Source("Sunroof", Listed({3: "closed", 8: "tilted", 6: "open"}), ("sunroof_position",)),
    "2210010": Source("Window calibration 1", NOT_EXPLAINED),
    "2210011": Source("Window calibration 2", NOT_EXPLAINED),
    "2210012": Source("Window calibration 3", NOT_EXPLAINED),
    "2210013": Source("Window calibration 4", NOT_EXPLAINED),
    # Climate. These feed switches, which are not created from status codes.
    "2202001": Source("A/C flag", OFF_ON, ("ac_active",)),
    # Air circulation ("chairClear", command 0x11).
    "2078020": Source("Air circulation", OFF_ON, ("circulation_active",), ()),
    "2222001": Source("Front demisting", OFF_ON, ("front_defrost_active",), ()),
    "2210032": Source("Rear demisting", OFF_ON, ("rear_defrost_active",), ()),
    **SEAT_CODES,
    "2060016": Source("Steering wheel heating", level_on, ("steering_wheel_active",), ()),
    "2310001": Source("GPS authorization", NOT_EXPLAINED),
}

# Top-level fields of getLastStatus. Those without a decoder are converted in
# ``map_snapshot`` and have their own place in the snapshot.
TOP_LEVEL_FIELDS: dict[str, Source] = {
    # 1 while the hybrid system is ready or remotely started. It does not say
    # that the combustion engine is turning. ``engine_running`` can be
    # overwritten for a time by a requested state; ``hybrid_system_active`` is
    # only ever what the vehicle reported.
    HYBRID_STATE_FIELD: Source(
        "Hybrid system state",
        OFF_ON,
        ("engine_running", "hybrid_system_active"),
        ("hybrid_system_active",),
    ),
    "acquisitionTime": Source("Acquisition time"),
    "updateTime": Source("Update time"),
    "latitude": Source("Latitude"),
    "longitude": Source("Longitude"),
    "deviceId": Source("Vehicle communication unit"),
}

# Entity key -> the source that makes the entity appear.
ENTITY_SOURCES: dict[str, str] = {
    key: name
    for name, source in (STATUS_CODES | TOP_LEVEL_FIELDS).items()
    for key in source.entity_keys
}
