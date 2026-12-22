"""Charging reason (modelStatus) with the API v2."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.goecharger.v2 import CHARGING_REASONS

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "sensor.goecharger_new_charging_reason"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger charges because it is forced on."""
    await _add(hass, "new", V2_HOST, "auto")
    state = hass.states.get(ENTITY_ID)
    assert state.state == "force_state_on"
    assert state.attributes["options"] == list(CHARGING_REASONS.values())
    assert len(CHARGING_REASONS) == 40


async def test_new_reason(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A new status shows the new reason."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    v2_status["modelStatus"] = 6
    await hass.config_entries.async_entries()[0].runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "energy_limit"


async def test_reason_of_firmware_60_4(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Reasons added with firmware 60.4 are known."""
    _, v2_status = chargers
    v2_status["modelStatus"] = 38
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID).state == "undervoltage_control"


async def test_unknown_reason(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A reason of a newer firmware is shown as unknown."""
    _, v2_status = chargers
    v2_status["modelStatus"] = 99
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID).state == "unknown"


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no charging reason: no sensor, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("sensor.goecharger_old_charging_reason") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
