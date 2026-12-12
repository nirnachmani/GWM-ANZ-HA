"""Diagnostics support for GWM ANZ.

The download is meant to be attached to a public issue. It is therefore built
from a fixed list of items; nothing from the cloud response or the config entry
is copied into it.
"""
from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .status_codes import (
    HYBRID_STATE_FIELD,
    STATUS_CODES,
    TOP_LEVEL_FIELDS,
    Listed,
    Source,
    finite_number,
    is_no_value,
    plain_text,
)

_STATUS_CODE = re.compile(r"[0-9]{7}")
_SHORT_NUMBER = re.compile(r"[0-9]{1,3}")


def _kind(text: str) -> str:
    """Describe a raw value, as stored in text form, without repeating it."""
    if is_no_value(text):
        return "no value"
    return "text" if finite_number(text) is None else "number"


def _timestamp(value: Any) -> str | None:
    """Return a timestamp only if it really is one."""
    parsed = dt_util.parse_datetime(value) if isinstance(value, str) else None
    return parsed.isoformat() if parsed else None


def _source(source: Source, raw: str | None) -> dict[str, Any]:
    """Describe what the vehicle reported for a known source."""
    result: dict[str, Any] = {"meaning": source.meaning, "reported": raw is not None and not is_no_value(raw)}
    if not result["reported"]:
        return result
    if source.decode is plain_text:  # free text from the cloud
        return result | {"type": _kind(raw)}
    reading = source.decode(raw)
    if reading is not None:
        return result | {"reading": reading}
    if isinstance(source.decode, Listed) and _SHORT_NUMBER.fullmatch(raw):
        return result | {"unexplained_value": int(raw)}
    return result | {"type": _kind(raw)}


def _vehicle(number: int, vehicle: dict[str, Any]) -> dict[str, Any]:
    """Describe one vehicle."""
    raw = {code: item["value"] for code, item in (vehicle.get("raw_items") or {}).items()}
    unknown = {code: value for code, value in raw.items() if code not in STATUS_CODES}
    codes = {code: _kind(value) for code, value in unknown.items() if _STATUS_CODE.fullmatch(code)}
    timestamps = vehicle.get("timestamps") or {}
    return {
        "vehicle": number,
        "timestamps": {key: _timestamp(timestamps.get(key)) for key in ("acquisition_time", "update_time", "last_refresh")},
        "hybrid_state": _source(TOP_LEVEL_FIELDS[HYBRID_STATE_FIELD], vehicle.get("raw_hybrid_state")),
        "codes": {code: _source(source, raw.get(code)) for code, source in STATUS_CODES.items()},
        "unknown_codes": dict(sorted(codes.items())),
        "other_unknown_entries": len(unknown) - len(codes),
    }


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    runtime = getattr(entry, "runtime_data", None)
    if runtime is None:  # the entry is not loaded
        return {"vehicles": []}
    return {
        "vehicles": [
            _vehicle(number, vehicle)
            for number, vehicle in enumerate(runtime.coordinator.vehicles, start=1)
        ]
    }
