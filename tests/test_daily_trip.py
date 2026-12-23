"""Departure time (att) and energy (ate) of Daily Trip with the API v2."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

TIME = "time.goecharger_new_daily_trip_time"
ENERGY = "number.goecharger_new_daily_trip_energy"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger departs at 06:00 with 18 kWh."""
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(TIME).state == "06:00:00"
    state = hass.states.get(ENERGY)
    assert float(state.state) == 18
    assert state.attributes["unit_of_measurement"] == "kWh"
    assert state.attributes["min"] == 0
    assert state.attributes["max"] == 100


@pytest.mark.parametrize(
    ("value", "seconds"), [("07:30:00", 27000), ("00:00:00", 0), ("23:59:59", 86399)]
)
async def test_set_time(hass: HomeAssistant, chargers, value, seconds) -> None:  # noqa: F811
    """The departure is written as seconds since midnight and shown at once."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "time", "set_value", {"entity_id": TIME, "time": value}, blocking=True
    )
    assert v2_status["att"] == seconds
    assert hass.states.get(TIME).state == value


@pytest.mark.parametrize(("value", "wh"), [(20.5, 20500), (0, 0)])
async def test_set_energy(hass: HomeAssistant, chargers, value, wh) -> None:  # noqa: F811
    """The energy is written in Wh and shown at once in kWh."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": ENERGY, "value": value}, blocking=True
    )
    assert v2_status["ate"] == wh
    assert float(hass.states.get(ENERGY).state) == value


async def test_energy_out_of_range(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """More than 100 kWh is refused."""
    _, v2_status = chargers
    await _add(hass, "new", V2_HOST, "auto")
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": ENERGY, "value": 150}, blocking=True
        )
    assert v2_status["ate"] == 18000


async def test_not_reported(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A charger without the values (older firmware) gets no entities."""
    _, v2_status = chargers
    del v2_status["att"]
    del v2_status["ate"]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(TIME) is None
    assert hass.states.get(ENERGY) is None


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no Daily Trip settings: no entities, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("time.goecharger_old_daily_trip_time") is None
    assert hass.states.get("number.goecharger_old_daily_trip_energy") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get(TIME)
    assert registry.async_get(ENERGY)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(TIME) is None
    assert registry.async_get(ENERGY) is None
