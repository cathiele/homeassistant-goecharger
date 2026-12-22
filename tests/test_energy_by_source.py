"""Energy of the session by source (whs, whg, whb, who) with the API v2."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

SOURCES = ("solar", "grid", "battery", "other")


def _entity(name: str, source: str) -> str:
    return f"sensor.goecharger_{name}_session_energy_{source}"


async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The recorded charger has no PV data: everything is "other"."""
    await _add(hass, "new", V2_HOST, "auto")
    for source in ("solar", "grid", "battery"):
        assert float(hass.states.get(_entity("new", source)).state) == 0
    other = hass.states.get(_entity("new", "other"))
    assert float(other.state) == 0.14333
    assert other.attributes["unit_of_measurement"] == "kWh"
    assert other.attributes["device_class"] == "energy"
    assert other.attributes["state_class"] == "total_increasing"


async def test_split(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """With PV data the energy is split (Wh to kWh)."""
    _, v2_status = chargers
    v2_status.update(whs=1500, whg=250.5, whb=100, who=0)
    await _add(hass, "new", V2_HOST, "auto")
    assert float(hass.states.get(_entity("new", "solar")).state) == 1.5
    assert float(hass.states.get(_entity("new", "grid")).state) == 0.2505
    assert float(hass.states.get(_entity("new", "battery")).state) == 0.1
    assert float(hass.states.get(_entity("new", "other")).state) == 0


async def test_older_firmware(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Firmware without the values: the sensors are unknown."""
    _, v2_status = chargers
    for key in ("whs", "whg", "whb", "who"):
        del v2_status[key]
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(_entity("new", "solar")).state == "unknown"


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has no energy by source: no sensors, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    for source in SOURCES:
        assert hass.states.get(_entity("old", source)) is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    for source in SOURCES:
        assert registry.async_get(_entity("new", source))
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    for source in SOURCES:
        assert registry.async_get(_entity("new", source)) is None
