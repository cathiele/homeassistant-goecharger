"""Tests for the entity categories of go-eCharger entities."""

import pytest

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


@pytest.mark.parametrize(
    ("entity_id", "category"),
    [
        ("sensor.goecharger_charger1_firmware", EntityCategory.DIAGNOSTIC),
        ("sensor.goecharger_charger1_serial_number", EntityCategory.DIAGNOSTIC),
        ("sensor.goecharger_charger1_wifi_ssid", EntityCategory.DIAGNOSTIC),
        ("sensor.goecharger_charger1_pre_contactor_l1", EntityCategory.DIAGNOSTIC),
        ("sensor.goecharger_charger1_charger_temp0", EntityCategory.DIAGNOSTIC),
        ("sensor.goecharger_charger1_car_status", None),
        ("sensor.goecharger_charger1_charger_temp", None),
        ("sensor.goecharger_charger1_p_all", None),
        ("sensor.goecharger_charger1_energy_total", None),
        ("switch.goecharger_charger1_allow_charging", None),
    ],
)
async def test_entity_category(
    hass: HomeAssistant, mock_charger, entity_id: str, category
) -> None:
    """Test technical details are diagnostic entities, still enabled."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity = er.async_get(hass).async_get(entity_id)
    assert entity.entity_category == category
    assert entity.disabled_by is None
    assert hass.states.get(entity_id) is not None


async def test_entity_category_existing_installation(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test existing entities keep their ID and get the category."""
    registry = er.async_get(hass)
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{CHARGER_NAME}_firmware",
        suggested_object_id=f"goecharger_{CHARGER_NAME}_firmware",
        config_entry=entry,
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity = registry.async_get(f"sensor.goecharger_{CHARGER_NAME}_firmware")
    assert entity.entity_category is EntityCategory.DIAGNOSTIC
    assert hass.states.get(entity.entity_id).state == "60.6"
