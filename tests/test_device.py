"""Tests for the go-eCharger device."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_HOST, CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


async def test_device_info(hass: HomeAssistant, mock_charger) -> None:
    """Test the device shows firmware and a link to the charger."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity = er.async_get(hass).async_get(f"sensor.goecharger_{CHARGER_NAME}_car_status")
    device = dr.async_get(hass).async_get(entity.device_id)
    assert device is not None
    assert device.identifiers == {(DOMAIN, CHARGER_NAME)}
    assert device.name == CHARGER_NAME
    assert device.manufacturer == "go-e"
    assert device.model == "HOME"
    assert device.sw_version == "60.6"
    # Anonymized in the recorded fixture.
    assert device.serial_number == "000000"
    assert device.configuration_url == f"http://{CHARGER_HOST}"

    # Sensors and the switch belong to the same device.
    entities = er.async_entries_for_device(er.async_get(hass), device.id)
    assert {entity.domain for entity in entities} == {"sensor", "switch", "number", "select"}
