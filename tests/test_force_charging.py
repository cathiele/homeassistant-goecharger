"""Force charging (frc) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "select.goecharger_new_force_state"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger is forced on."""
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID).state == "on"


@pytest.mark.parametrize(("option", "value"), [("off", 1), ("neutral", 0), ("on", 2)])
async def test_select(hass: HomeAssistant, chargers, option, value) -> None:  # noqa: F811
    """The option is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": ENTITY_ID, "option": option}, blocking=True
    )
    assert v2_status["frc"] == value
    assert hass.states.get(ENTITY_ID).state == option


@pytest.mark.parametrize(("service", "option"), [("turn_off", "off"), ("turn_on", "neutral")])
async def test_switch(hass: HomeAssistant, chargers, service, option) -> None:  # noqa: F811
    """The switch "Allow charging" sets off or neutral."""
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "switch", service, {"entity_id": "switch.goecharger_new_allow_charging"}, blocking=True
    )
    assert hass.states.get(ENTITY_ID).state == option


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no force state: no select, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("select.goecharger_old_force_state") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
