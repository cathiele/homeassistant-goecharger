"""Wi-Fi signal (rssi) and grid frequency (fhz) with the API v2."""

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CHARGER_HOST
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

SIGNAL = "sensor.goecharger_new_wifi_signal"
FREQUENCY = "sensor.goecharger_new_grid_frequency"


async def test_disabled_diagnostic(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Both are diagnostic sensors, disabled for new chargers."""
    await _add(hass, "new", V2_HOST, "auto")
    registry = er.async_get(hass)
    for entity_id in (SIGNAL, FREQUENCY):
        entry = registry.async_get(entity_id)
        assert entry.entity_category is EntityCategory.DIAGNOSTIC
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        assert hass.states.get(entity_id) is None


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_state(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Values of the recorded charger."""
    await _add(hass, "new", V2_HOST, "auto")
    signal = hass.states.get(SIGNAL)
    assert int(signal.state) == -47
    assert signal.attributes["unit_of_measurement"] == "dBm"
    frequency = hass.states.get(FREQUENCY)
    assert float(frequency.state) == 49.942
    assert frequency.attributes["unit_of_measurement"] == "Hz"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_frequency_unknown(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The charger sends 0 Hz when it does not know the frequency."""
    _, v2_status = chargers
    v2_status["fhz"] = 0
    await _add(hass, "new", V2_HOST, "auto")
    assert hass.states.get(FREQUENCY).state == "unknown"


async def test_not_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The API v1 has neither value: no sensors, removed after a change."""
    await _add(hass, "old", CHARGER_HOST, "auto")
    registry = er.async_get(hass)
    assert registry.async_get("sensor.goecharger_old_wifi_signal") is None

    entry = await _add(hass, "new", V2_HOST, "v2")
    assert registry.async_get(SIGNAL)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(SIGNAL) is None
    assert registry.async_get(FREQUENCY) is None
