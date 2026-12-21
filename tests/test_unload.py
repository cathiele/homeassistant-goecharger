"""Tests for unloading the go-eCharger integration."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN
from custom_components.goecharger.coordinator import async_get_coordinators

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


async def test_unload_and_reload_entry(hass: HomeAssistant, mock_charger) -> None:
    """Test unloading removes the entities and a reload sets them up again."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert CHARGER_NAME not in async_get_coordinators(hass)
    for entity_id in (
        f"sensor.goecharger_{CHARGER_NAME}_car_status",
        f"switch.goecharger_{CHARGER_NAME}_allow_charging",
    ):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_car_status")
    assert state.state == "Charger ready, no vehicle"
