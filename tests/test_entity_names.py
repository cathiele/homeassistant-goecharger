"""Tests for the names and icons of the go-eCharger entities."""

import json
from pathlib import Path

import pytest

from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA

COMPONENT = Path(__file__).parent.parent / "custom_components" / "goecharger"


def _load(name: str) -> dict:
    return json.loads((COMPONENT / name).read_text(encoding="utf-8"))


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize(
    ("entity_id", "name"),
    [
        (f"sensor.goecharger_{CHARGER_NAME}_car_status", "Car status"),
        (f"sensor.goecharger_{CHARGER_NAME}_p_all", "Power"),
        (f"sensor.goecharger_{CHARGER_NAME}_charger_err", "Error"),
        (f"switch.goecharger_{CHARGER_NAME}_allow_charging", "Charging allowed"),
        (f"number.goecharger_{CHARGER_NAME}_max_current", "Max current"),
        (f"select.goecharger_{CHARGER_NAME}_stop_mode", "Stop mode"),
    ],
)
async def test_friendly_name(
    hass: HomeAssistant, mock_charger, entity_id: str, name: str
) -> None:
    """Test the entity name follows the name of the charger."""
    await _setup(hass)

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_FRIENDLY_NAME] == f"{CHARGER_NAME} {name}"


async def test_entity_ids_and_translations(hass: HomeAssistant, mock_charger) -> None:
    """Test every entity keeps its ID and has a translated name."""
    entry = await _setup(hass)
    english = _load("translations/en.json")["entity"]

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 55
    for entity in entities:
        platform = entity.entity_id.split(".")[0]
        # IDs as before: <platform>.goecharger_<name>_<key>
        assert entity.entity_id == (
            f"{platform}.goecharger_{CHARGER_NAME}_{entity.translation_key}"
        )
        assert entity.has_entity_name
        assert english[platform][entity.translation_key]["name"]


@pytest.mark.parametrize("language", ["de"])
def test_translations_complete(language: str) -> None:
    """Test every entity name and state has a translation."""
    english = _load("translations/en.json")["entity"]
    translated = _load(f"translations/{language}.json")["entity"]

    assert translated.keys() == english.keys()
    for platform, entities in english.items():
        assert translated[platform].keys() == entities.keys(), platform
        for key, texts in entities.items():
            assert translated[platform][key].keys() == texts.keys(), key
            if "state" in texts:
                assert translated[platform][key]["state"].keys() == texts["state"].keys()


def test_icons_for_known_entities() -> None:
    """Test icons are only defined for existing entities and states."""
    english = _load("translations/en.json")["entity"]
    icons = _load("icons.json")["entity"]

    for platform, entities in icons.items():
        for key, icon in entities.items():
            assert key in english[platform], key
            assert icon["default"].startswith("mdi:")
            if platform == "select":
                assert icon["state"].keys() == english[platform][key]["state"].keys()
