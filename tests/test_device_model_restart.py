"""Device model and restart button with the API v2."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401


async def test_device_model(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """API v2 reports model and variant; API v1 stays "HOME"."""
    old = await _add(hass, "old", CHARGER_HOST, "auto")
    new = await _add(hass, "new", V2_HOST, "auto")
    devices = dr.async_get(hass)

    def model(entry):
        (device,) = dr.async_entries_for_config_entry(devices, entry.entry_id)
        return device.model

    assert model(new) == "go-eCharger V4 11 kW"
    assert model(old) == "HOME"


async def test_restart(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The button restarts the charger (rst)."""
    mock, _ = chargers
    await _add(hass, "new", V2_HOST, "auto")
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.goecharger_new_restart"}, blocking=True
    )
    assert any("/api/set?rst=" in call.args[0] for call in mock.call_args_list)


async def test_no_restart_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 cannot restart the charger: no button, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    assert hass.states.get("button.goecharger_old_restart") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    registry = er.async_get(hass)
    assert registry.async_get("button.goecharger_new_restart")
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get("button.goecharger_new_restart") is None
