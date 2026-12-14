"""Fixtures for the GWM ANZ tests. Nothing here contacts the cloud or a vehicle."""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gwm_anz.api import CommandResult, GwmAnzApiError, GwmAnzClient
from custom_components.gwm_anz.const import DOMAIN

from .common import ACCOUNT, BASICS, CAPABILITIES, VEHICLE, VIN, status


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load the integration from this repository."""


class FakeCloud:
    """The requests of a poll, answered from memory."""

    def __init__(self) -> None:
        self.vehicles: list[dict[str, Any]] = [dict(VEHICLE)]
        self.status: dict[str, Any] = {VIN: status("alpha_status")}
        self.capabilities: Any = CAPABILITIES
        self.command_result: Any = None
        self.fail = False
        self.requests: list[str] = []

    async def get_vehicles(self) -> list[dict[str, Any]]:
        self.requests.append("vehicles")
        if self.fail:
            raise GwmAnzApiError("cloud down")
        return self.vehicles

    async def get_status(self, encrypted_vin, model_id=None):
        self.requests.append("status")
        return self.status[encrypted_vin]

    async def get_basics(self, encrypted_vin):
        self.requests.append("basics")
        return BASICS

    async def get_capabilities(self, encrypted_vin):
        self.requests.append("capabilities")
        return self.capabilities

    async def get_command_result(self, seq_no, encrypted_vin):
        return self.command_result

    async def send_command(self, encrypted_vin, *args, **kwargs):
        return CommandResult("seq", encrypted_vin, "queued", "queued", {})


@pytest.fixture
def cloud():
    """Replace every request the integration can make."""
    fake = FakeCloud()
    with (
        patch.object(GwmAnzClient, "async_get_vehicles", side_effect=fake.get_vehicles),
        patch.object(GwmAnzClient, "async_get_status", side_effect=fake.get_status),
        patch.object(GwmAnzClient, "async_get_basics", side_effect=fake.get_basics),
        patch.object(GwmAnzClient, "async_get_capabilities", side_effect=fake.get_capabilities),
        patch.object(GwmAnzClient, "async_command_status", side_effect=fake.get_command_result),
        patch.object(GwmAnzClient, "async_send_cmd", side_effect=fake.send_command),
        patch.object(GwmAnzClient, "async_persist_remote_ctl_info", AsyncMock(return_value={})),
        patch.object(GwmAnzClient, "_request", side_effect=AssertionError("real request")),
        patch("custom_components.gwm_anz.coordinator._POST_COMMAND_REFRESH_DELAYS", ()),
    ):
        yield fake


@pytest.fixture
def entry(hass):
    """Return a config entry that is not set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=ACCOUNT,
        unique_id=ACCOUNT,
        data={
            "account": ACCOUNT,
            "password": "test-password",
            "country": "AU",
            "device_id": "testdeviceid0001",
            "security_password": "1234",
            "access_token": "test-access-token",
            "refresh_token": "test-refresh-token",
        },
    )
    entry.add_to_hass(hass)
    return entry
