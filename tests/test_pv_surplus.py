"""PV surplus settings of the eco mode (fup, fst) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

SWITCH = "switch.goecharger_new_use_pv_surplus"
NUMBER = "number.goecharger_new_pv_starting_power"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger does not use PV surplus and starts at 1400 W."""
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(SWITCH).state == "off"
    state = hass.states.get(NUMBER)
    assert float(state.state) == 1400
    assert state.attributes["unit_of_measurement"] == "W"


@pytest.mark.parametrize(("service", "value"), [("turn_on", True), ("turn_off", False)])
async def test_switch(hass: HomeAssistant, chargers, service, value) -> None:  # noqa: F811
    """The switch is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)
    assert v2_status["fup"] is value
    assert hass.states.get(SWITCH).state == ("on" if value else "off")


async def test_starting_power(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The starting power is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": NUMBER, "value": 2500}, blocking=True
    )
    assert v2_status["fst"] == 2500
    assert float(hass.states.get(NUMBER).state) == 2500


async def test_not_reported(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A charger without the values (older firmware) gets no entities."""
    _, v2_status = chargers
    del v2_status["fup"]
    del v2_status["fst"]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(SWITCH) is None
    assert hass.states.get(NUMBER) is None
    assert hass.states.get("switch.goecharger_new_allow_charging")


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no PV settings: no entities, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("switch.goecharger_old_use_pv_surplus") is None
    assert hass.states.get("switch.goecharger_old_allow_charging")

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(SWITCH)
    assert registry.async_get(NUMBER)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(SWITCH) is None
    assert registry.async_get(NUMBER) is None
    assert registry.async_get("switch.goecharger_new_allow_charging")
