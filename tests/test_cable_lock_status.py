"""State of the cable lock (cus) with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

ENTITY_ID = "sensor.goecharger_new_cable_lock_status"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger is locked."""
    await _add(hass, "new", V2_HOST, "auto")
    state = hass.states.get(ENTITY_ID)
    assert state.state == "locked"
    assert state.attributes["options"] == [
        "unlocked", "unlock_failed", "locked", "lock_failed", "unlocked_power_outage"
    ]


@pytest.mark.parametrize(
    ("cus", "expected"),
    [(1, "unlocked"), (2, "unlock_failed"), (4, "lock_failed"), (5, "unlocked_power_outage"),
     (0, "unknown"), (9, "unknown")],
)
async def test_states(hass: HomeAssistant, chargers, cus, expected) -> None:  # noqa: F811
    """Every state; 0 (unknown) and new codes are shown as unknown."""
    _, v2_status = chargers
    v2_status["cus"] = cus
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(ENTITY_ID).state == expected


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no state of the lock: no sensor, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("sensor.goecharger_old_cable_lock_status") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
