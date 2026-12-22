"""Phase switching (psm) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "select.goecharger_new_phase_mode"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger is set to 1 phase."""
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID).state == "one"


@pytest.mark.parametrize(("option", "value"), [("three", 2), ("auto", 0), ("one", 1)])
async def test_select(hass: HomeAssistant, chargers, option, value) -> None:  # noqa: F811
    """The option is written with the API v2 and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": ENTITY_ID, "option": option}, blocking=True
    )
    assert v2_status["psm"] == value
    assert hass.states.get(ENTITY_ID).state == option


async def test_unknown_option(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Only the offered options can be chosen."""
    await _add(hass, "new", V2_HOST, "auto")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": ENTITY_ID, "option": "two"}, blocking=True
        )


async def test_no_phase_switching(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A charger without phase switching (no psm) has no select for it."""
    _, v2_status = chargers
    del v2_status["psm"]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID) is None


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no phase switching: no select, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("select.goecharger_old_phase_mode") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
