"""Charging mode (lmo) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "select.goecharger_new_charging_mode"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger uses the default mode."""
    await _add(hass, "new", V2_HOST, "auto")
    state = hass.states.get(ENTITY_ID)
    assert state.state == "default"
    assert state.attributes["options"] == ["default", "eco", "next_trip"]


@pytest.mark.parametrize(("option", "value"), [("eco", 4), ("next_trip", 5), ("default", 3)])
async def test_select(hass: HomeAssistant, chargers, option, value) -> None:  # noqa: F811
    """The option is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": ENTITY_ID, "option": option}, blocking=True
    )
    assert v2_status["lmo"] == value
    assert hass.states.get(ENTITY_ID).state == option


async def test_unknown_mode(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A mode of a newer firmware is shown as unknown."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    v2_status["lmo"] = 9
    await hass.config_entries.async_entries()[0].runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "unknown"


async def test_not_reported(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A charger without the value (older firmware) gets no select."""
    _, v2_status = chargers
    del v2_status["lmo"]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID) is None


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no charging mode: no select, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("select.goecharger_old_charging_mode") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
