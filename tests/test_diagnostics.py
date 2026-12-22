"""Tests for the go-eCharger diagnostics."""

import json
from unittest.mock import MagicMock, patch

import pytest
import requests

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.goecharger.const import DOMAIN
from custom_components.goecharger.coordinator import MAX_RECORDED_WRITES
from custom_components.goecharger.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import FIXTURES, load_status
from .const import (
    CHARGER_HOST,
    CHARGER_NAME,
    FIXTURE_CHARGING,
    FIXTURE_IDLE,
    MOCK_CONFIG_ENTRY_DATA,
)

REDACTED = "**REDACTED**"


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _respond_with(mock_charger, status: dict) -> None:
    def fake_get(url, *args, **kwargs):
        response = MagicMock()
        response.json.return_value = status
        return response

    mock_charger.side_effect = fake_get


async def test_diagnostics(hass: HomeAssistant, mock_charger) -> None:
    """Test diagnostics contain the status without personal data."""
    entry = await _setup(hass)

    # A status as a charger sends it, with personal data.
    status = {
        **load_status(FIXTURE_IDLE),
        "sse": "123456",
        "wss": "MyHomeWifi",
        "wke": "secret-wifi-key",
        "rca": "0123456789ab",
        "rna": "Alice",
        "rn2": "",
        "mck": "cloud-key",
        "cloud_token": "abc",
    }
    _respond_with(mock_charger, status)
    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["entry"]["host"] == REDACTED
    assert result["entry"]["name"] == CHARGER_NAME
    assert result["coordinator"] == {
        "last_update_success": True,
        "update_interval": "0:00:20",
    }
    assert result["status"]["car_status"] == "Charger ready, no vehicle"
    assert result["status"]["serial_number"] == REDACTED
    assert result["status"]["wifi_ssid"] == REDACTED
    assert result["last_writes"] == []

    raw = result["fixture"]["status"]
    assert raw["sse"] == "000000"
    assert raw["wss"] == "SSID"
    assert raw["wke"] == "********"
    assert raw["rca"] == "REDACTED"
    assert raw["rna"] == "REDACTED"
    assert raw["rn2"] == ""
    assert raw["mck"] == ""
    assert raw["cloud_token"] == "********"
    assert raw["car"] == status["car"]
    text = json.dumps(result)
    for secret in ("123456", "MyHomeWifi", "secret-wifi-key", "Alice", CHARGER_HOST):
        assert secret not in text, secret


async def test_diagnostics_fixture_format(hass: HomeAssistant, mock_charger) -> None:
    """Test "fixture" has the format of tests/fixtures/ (record_status.py)."""
    entry = await _setup(hass)
    recorded = json.loads((FIXTURES / FIXTURE_CHARGING).read_text(encoding="utf-8"))
    _respond_with(mock_charger, recorded["status"])

    fixture = (await async_get_config_entry_diagnostics(hass, entry))["fixture"]

    assert fixture["status"] == recorded["status"]
    assert set(fixture["_meta"]) == set(recorded["_meta"])
    assert fixture["_meta"]["firmware"] == "60.6"
    assert fixture["_meta"]["hardware"] == "unknown"
    assert fixture["_meta"]["label"] == "diagnostics"


async def test_diagnostics_charger_unreachable(hass: HomeAssistant, mock_charger) -> None:
    """Test diagnostics work while the charger cannot be reached."""
    entry = await _setup(hass)

    with patch(
        "custom_components.goecharger.diagnostics.requests.get",
        side_effect=requests.exceptions.ConnectionError(
            f"HTTPConnectionPool(host='{CHARGER_HOST}', port=80)"
        ),
    ):
        result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["fixture"] == {
        "error": f"ConnectionError: HTTPConnectionPool(host='{REDACTED}', port=80)"
    }
    assert result["status"]["car_status"] == "Charger ready, no vehicle"


async def test_diagnostics_last_writes(hass: HomeAssistant, mock_charger) -> None:
    """Test settings written by services and the switch are listed."""
    entry = await _setup(hass)

    await hass.services.async_call(
        DOMAIN, "set_max_current", {"max_current": 10}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, "set_cable_lock_mode", {"cable_lock_mode": 2}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_on",
        {"entity_id": f"switch.goecharger_{CHARGER_NAME}_allow_charging"},
        blocking=True,
    )

    mock_charger.side_effect = requests.exceptions.ConnectionError(
        f"HTTPConnectionPool(host='{CHARGER_HOST}', port=80)"
    )
    with pytest.raises((HomeAssistantError, requests.exceptions.ConnectionError)):
        await hass.services.async_call(
            DOMAIN, "set_charge_limit", {"charge_limit": 5}, blocking=True
        )

    writes = (await async_get_config_entry_diagnostics(hass, entry))["last_writes"]

    assert [(write["call"], write["result"]) for write in writes] == [
        ("setTmpMaxCurrent(10)", "ok"),
        ("setCableLockMode(CableLockMode.LOCKED (2))", "ok"),
        ("setAllowCharging(True)", "ok"),
        (
            "setChargeLimit(5)",
            f"ConnectionError: HTTPConnectionPool(host='{REDACTED}', port=80)",
        ),
    ]
    assert all("time" in write for write in writes)


async def test_diagnostics_last_writes_limit(hass: HomeAssistant, mock_charger) -> None:
    """Test only the last writes are kept."""
    entry = await _setup(hass)

    for current in range(6, 6 + MAX_RECORDED_WRITES + 5):
        await hass.services.async_call(
            DOMAIN, "set_max_current", {"max_current": current}, blocking=True
        )

    writes = (await async_get_config_entry_diagnostics(hass, entry))["last_writes"]

    assert len(writes) == MAX_RECORDED_WRITES
    assert writes[-1]["call"] == f"setTmpMaxCurrent({6 + MAX_RECORDED_WRITES + 4})"


async def test_diagnostics_download(
    hass: HomeAssistant, hass_client, mock_charger
) -> None:
    """Test Home Assistant offers the diagnostics download."""
    assert await async_setup_component(hass, "diagnostics", {})
    entry = await _setup(hass)

    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert result["status"]["car_status"] == "Charger ready, no vehicle"
    assert result["fixture"]["_meta"]["firmware"] == "60.6"


async def test_diagnostics_entry_not_loaded(
    hass: HomeAssistant, hass_client, mock_charger
) -> None:
    """Diagnostics of a charger that could not be set up (e.g. offline at start).

    Home Assistant offers the download also for such an entry: it shows
    the state of the entry and the error.
    """
    assert await async_setup_component(hass, "diagnostics", {})
    mock_charger.side_effect = requests.exceptions.ConnectionError(
        f"HTTPConnectionPool(host='{CHARGER_HOST}', port=80)"
    )
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with patch(
        "custom_components.goecharger.diagnostics.requests.get",
        side_effect=requests.exceptions.ConnectionError(
            f"HTTPConnectionPool(host='{CHARGER_HOST}', port=80)"
        ),
    ):
        result = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert result["entry_state"] == "setup_retry"
    assert result["coordinator"] is None
    assert result["status"] == {}
    assert result["fixture"] == {
        "error": f"ConnectionError: HTTPConnectionPool(host='{REDACTED}', port=80)"
    }
    assert result["entry"]["host"] == REDACTED
