"""Tests for the options of a go-eCharger: settings that do not change the connection."""

from datetime import timedelta

import pytest
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import (
    CONF_CORRECTION_FACTOR,
    CONF_MAX_CURRENT_LIMIT,
    DOMAIN,
)
from custom_components.goecharger.diagnostics import async_get_config_entry_diagnostics

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA

OPTIONS = {
    CONF_SCAN_INTERVAL: 45,
    CONF_CORRECTION_FACTOR: "1.5",
    CONF_MAX_CURRENT_LIMIT: "16",
}


async def _setup(hass: HomeAssistant, data=None, options=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=CHARGER_NAME,
        data=data or MOCK_CONFIG_ENTRY_DATA,
        options=options or {},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _suggested(result) -> dict:
    return {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
    }


def _total(hass: HomeAssistant) -> float:
    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_energy_total")
    return float(state.state)


def _total_corrected(hass: HomeAssistant) -> float:
    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_energy_total_corrected")
    return float(state.state)


def _max(hass: HomeAssistant) -> float:
    state = hass.states.get(f"number.goecharger_{CHARGER_NAME}_absolute_max_current")
    return state.attributes["max"]


async def test_options_show_current_settings(hass: HomeAssistant, mock_charger) -> None:
    """Test the form shows the settings of the setup; entries without a limit allow 32 A."""
    entry = await _setup(
        hass, {**MOCK_CONFIG_ENTRY_DATA, CONF_SCAN_INTERVAL: 30, CONF_CORRECTION_FACTOR: "1.1"}
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert _suggested(result) == {
        CONF_SCAN_INTERVAL: 30,
        CONF_CORRECTION_FACTOR: "1.1",
        CONF_MAX_CURRENT_LIMIT: "32",
    }


async def test_options_change_and_reload(hass: HomeAssistant, mock_charger) -> None:
    """Test the new settings are stored and used after the reload."""
    entry = await _setup(hass)
    assert _max(hass) == 32
    assert _total_corrected(hass) == pytest.approx(_total(hass))

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], OPTIONS)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {**OPTIONS, CONF_MAX_CURRENT_LIMIT: 16}
    # The setup data is not changed.
    assert entry.data == MOCK_CONFIG_ENTRY_DATA
    # Reloaded with the new settings
    assert entry.runtime_data.update_interval == timedelta(seconds=45)
    assert _max(hass) == 16
    assert _total_corrected(hass) == pytest.approx(_total(hass) * 1.5)


async def test_options_shown_again(hass: HomeAssistant, mock_charger) -> None:
    """Test the form shows the options once they were changed."""
    entry = await _setup(hass, options={**OPTIONS, CONF_MAX_CURRENT_LIMIT: 16})

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert _suggested(result) == OPTIONS


async def test_options_win_over_setup(hass: HomeAssistant, mock_charger) -> None:
    """Test the options are used instead of the settings of the setup."""
    entry = await _setup(
        hass,
        {**MOCK_CONFIG_ENTRY_DATA, CONF_SCAN_INTERVAL: 30, CONF_MAX_CURRENT_LIMIT: 32},
        {CONF_SCAN_INTERVAL: 60, CONF_MAX_CURRENT_LIMIT: 16},
    )

    assert entry.runtime_data.update_interval == timedelta(seconds=60)
    assert _max(hass) == 16


async def test_options_minimum_interval(hass: HomeAssistant, mock_charger) -> None:
    """Test a poll interval below 10 seconds is raised to 10 seconds."""
    entry = await _setup(hass, options={CONF_SCAN_INTERVAL: 1})

    assert entry.runtime_data.update_interval == timedelta(seconds=10)


async def test_options_in_diagnostics(hass: HomeAssistant, mock_charger) -> None:
    """Test the diagnostics show the options."""
    entry = await _setup(hass, options={CONF_SCAN_INTERVAL: 45})

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result["options"] == {CONF_SCAN_INTERVAL: 45}
    assert result["coordinator"]["update_interval"] == "0:00:45"
