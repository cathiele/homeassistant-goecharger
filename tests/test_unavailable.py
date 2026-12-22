"""Tests for a charger that cannot be reached."""

from datetime import timedelta
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import aiohttp
import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.goecharger.const import DOMAIN
from custom_components.goecharger.coordinator import async_get_coordinators

from .conftest import answer, charger_error, load_status
from .const import CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA

ENTITIES = (
    f"sensor.goecharger_{CHARGER_NAME}_car_status",
    f"switch.goecharger_{CHARGER_NAME}_allow_charging",
)


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=21))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_charger_unreachable_at_startup(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Test the setup is retried when the charger cannot be reached."""
    with charger_error(aiohttp.ClientConnectionError):
        entry = await _setup(hass)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert CHARGER_NAME not in async_get_coordinators(hass)
    assert "KeyError" not in caplog.text


async def test_status_without_car_state(
    hass: HomeAssistant, mock_charger, freezer: FrozenDateTimeFactory
) -> None:
    """Test the entities are unavailable while the answer has no state of the car."""
    await _setup(hass)

    mock_charger.side_effect = lambda url: answer({"fwv": "60.6"})
    await _tick(hass, freezer)

    for entity_id in ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientConnectionError,
        TimeoutError,
        ValueError("Expecting value: line 1 column 1 (char 0)"),
    ],
)
async def test_charger_goes_offline_and_comes_back(
    hass: HomeAssistant,
    mock_charger,
    error,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test entities become unavailable and recover with the charger."""
    await _setup(hass)
    for entity_id in ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE

    status = load_status(FIXTURE_IDLE)
    mock_charger.side_effect = error
    await _tick(hass, freezer)
    await _tick(hass, freezer)

    for entity_id in ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    # Logged once, not on every update.
    assert caplog.text.count(f"Error fetching {DOMAIN} {CHARGER_NAME} data") == 1

    def fake_get(url, *args, **kwargs):
        response = MagicMock()
        response.json.return_value = status
        return response

    mock_charger.side_effect = fake_get
    await _tick(hass, freezer)

    for entity_id in ENTITIES:
        assert hass.states.get(entity_id).state != STATE_UNAVAILABLE
    assert "data recovered" in caplog.text
