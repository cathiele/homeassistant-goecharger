"""Tests for setting up the go-eCharger integration with recorded data."""

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .conftest import load_status
from .const import (
    CHARGER_NAME,
    FIXTURE_CHARGING,
    FIXTURE_CHARGING_10A,
    FIXTURE_CONNECTED,
    FIXTURE_IDLE,
    MOCK_CONFIG_ENTRY_DATA,
)


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, platform: str, key: str) -> str:
    state = hass.states.get(f"{platform}.goecharger_{CHARGER_NAME}_{key}")
    assert state is not None, key
    return state.state


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_setup_entry(hass: HomeAssistant, mock_charger) -> None:
    """Test a config entry loads and creates the sensors and the switch."""
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor", "energy_total") == "7517.1"
    assert _state(hass, "sensor", "charge_limit") == "18.0"
    assert _state(hass, "sensor", "cable_max_current") == "20"
    assert _state(hass, "sensor", "firmware") == "60.6"


@pytest.mark.parametrize(
    ("charger_fixture", "car_status", "allow_charging"),
    [
        (FIXTURE_IDLE, "Charger ready, no vehicle", "off"),
        (FIXTURE_CONNECTED, "Waiting for vehicle", "off"),
        (FIXTURE_CHARGING, "charging", "on"),
        (FIXTURE_CHARGING_10A, "charging", "on"),
    ],
)
async def test_charger_states(
    hass: HomeAssistant, mock_charger, car_status: str, allow_charging: str
) -> None:
    """Test the car status and the allow charging switch for each state."""
    await _setup(hass)

    assert _state(hass, "sensor", "car_status") == car_status
    assert _state(hass, "switch", "allow_charging") == allow_charging


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
async def test_charging_single_phase(hass: HomeAssistant, mock_charger) -> None:
    """Test measurements while charging on one phase at 6 A."""
    await _setup(hass)

    assert _state(hass, "sensor", "charger_max_current") == "6"
    assert _state(hass, "sensor", "i_l1") == "5.8"
    assert _state(hass, "sensor", "i_l2") == "0.0"
    assert _state(hass, "sensor", "p_l1") == "1.3"
    assert _state(hass, "sensor", "p_all") == "1.31"
    assert _state(hass, "sensor", "post_contactor_l1") == "on"
    assert _state(hass, "sensor", "post_contactor_l2") == "off"
    # goecharger 0.2.0 keeps the decimals that firmware 60.x sends
    assert _state(hass, "sensor", "u_l1") == "234.36"
    assert _state(hass, "sensor", "u_n") == "2.79"
    assert _state(hass, "sensor", "lf_l1") == "94.921"
    # and reports missing temperatures as unknown instead of 0 °C
    assert _state(hass, "sensor", "charger_temp") == "unknown"
    assert _state(hass, "sensor", "charger_temp0") == "unknown"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING_10A])
async def test_charging_three_phases(hass: HomeAssistant, mock_charger) -> None:
    """Test measurements while charging on three phases at 10 A."""
    await _setup(hass)

    assert _state(hass, "sensor", "charger_max_current") == "10"
    assert _state(hass, "sensor", "i_l1") == "9.6"
    assert _state(hass, "sensor", "i_l3") == "9.7"
    assert _state(hass, "sensor", "p_all") == "6.71"
    assert _state(hass, "sensor", "post_contactor_l2") == "on"
    assert _state(hass, "sensor", "post_contactor_l3") == "on"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
async def test_temperature_sensor_null(hass: HomeAssistant, mock_charger) -> None:
    """A temperature sensor that sends null is unknown, the others still work (#60)."""
    status = load_status(FIXTURE_CHARGING) | {"tma": [30.5, None, 31.0, None]}
    mock_charger.side_effect = None
    mock_charger.return_value.json.return_value = status
    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor", "charger_temp") == "30"
    assert _state(hass, "sensor", "charger_temp0") == "30.5"
    assert _state(hass, "sensor", "charger_temp1") == "unknown"
    assert _state(hass, "sensor", "charger_temp2") == "31.0"
    assert _state(hass, "sensor", "i_l1") == "5.8"
