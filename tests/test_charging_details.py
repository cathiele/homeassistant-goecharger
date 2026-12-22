"""Allowed current, charging duration and average power with the API v2."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

SENSORS = ("allowed_current", "charging_duration", "power_average")


def _entity(name: str, key: str) -> str:
    return f"sensor.goecharger_{name}_{key}"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Values of the recorded charger, which charges at 6 A."""
    await _add(hass, "new", V2_HOST, "auto")
    current = hass.states.get(_entity("new", "allowed_current"))
    assert float(current.state) == 6
    assert current.attributes["unit_of_measurement"] == "A"
    assert current.attributes["device_class"] == "current"
    duration = hass.states.get(_entity("new", "charging_duration"))
    # cdi: charging since 124.968 s (rbt - start)
    assert float(duration.state) == 124.968
    assert duration.attributes["device_class"] == "duration"
    power = hass.states.get(_entity("new", "power_average"))
    assert float(power.state) == 2858.9
    assert power.attributes["unit_of_measurement"] == "W"
    assert power.attributes["state_class"] == "measurement"


async def test_last_charging(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """When not charging, the duration of the last charging is shown."""
    _, v2_status = chargers
    v2_status["cdi"] = {"type": 1, "value": 3600000}
    v2_status["acu"] = None
    await _add(hass, "new", V2_HOST, "auto")
    assert float(hass.states.get(_entity("new", "charging_duration")).state) == 3600
    assert hass.states.get(_entity("new", "allowed_current")).state == "unknown"


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has none of these values: no sensors, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    for key in SENSORS:
        assert hass.states.get(_entity("old", key)) is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    for key in SENSORS:
        assert registry.async_get(_entity("new", key))
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    for key in SENSORS:
        assert registry.async_get(_entity("new", key)) is None
