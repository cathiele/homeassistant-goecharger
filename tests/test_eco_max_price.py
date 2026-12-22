"""Highest price of the eco mode (awp) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "number.goecharger_new_eco_max_price"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger has 3 ct/kWh."""
    await _add(hass, "new", V2_HOST, "auto")
    state = hass.states.get(ENTITY_ID)
    assert float(state.state) == 3
    assert state.attributes["unit_of_measurement"] == "ct/kWh"
    assert state.attributes["min"] == -100


@pytest.mark.parametrize("price", [12.5, -2.0, 0.0])
async def test_set(hass: HomeAssistant, chargers, price) -> None:  # noqa: F811
    """The price is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": ENTITY_ID, "value": price}, blocking=True
    )
    assert v2_status["awp"] == price
    assert float(hass.states.get(ENTITY_ID).state) == price


async def test_out_of_range(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A price outside -100 to 100 is refused."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": ENTITY_ID, "value": 150}, blocking=True
        )
    assert v2_status["awp"] == 3


async def test_not_reported(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A charger without the value (older firmware) gets no number."""
    _, v2_status = chargers
    del v2_status["awp"]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID) is None


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no eco price: no number, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("number.goecharger_old_eco_max_price") is None
    assert hass.states.get("number.goecharger_old_max_current")

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
    assert registry.async_get("number.goecharger_new_max_current")
