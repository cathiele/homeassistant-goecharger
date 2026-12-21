"""Tests for the go-eCharger sensors."""

import pytest

from homeassistant.components.sensor import ATTR_STATE_CLASS, SensorStateClass
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, FIXTURE_CHARGING, MOCK_CONFIG_ENTRY_DATA


@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
@pytest.mark.parametrize(
    ("key", "state_class"),
    [
        ("energy_total", SensorStateClass.TOTAL_INCREASING),
        ("current_session_charged_energy", SensorStateClass.TOTAL_INCREASING),
        ("p_all", SensorStateClass.MEASUREMENT),
        ("p_l1", SensorStateClass.MEASUREMENT),
        ("i_l1", SensorStateClass.MEASUREMENT),
        ("u_l1", SensorStateClass.MEASUREMENT),
        ("lf_l1", SensorStateClass.MEASUREMENT),
        ("charger_temp", SensorStateClass.MEASUREMENT),
        ("car_status", None),
        ("charger_max_current", None),
        ("firmware", None),
    ],
)
async def test_state_class(
    hass: HomeAssistant, mock_charger, key: str, state_class
) -> None:
    """Test measurements have a state class, so statistics are recorded."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}")
    assert state.attributes.get(ATTR_STATE_CLASS) == state_class
    if state_class is SensorStateClass.MEASUREMENT:
        float(state.state)
