"""Tests for the import of chargers from configuration.yaml."""

from datetime import timedelta
import json
from pathlib import Path
import string
from unittest.mock import patch

import pytest
import aiohttp

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import (
    CONF_CORRECTION_FACTOR,
    CONF_MAX_CURRENT_LIMIT,
    CONF_NAME,
    DOMAIN,
)
from custom_components.goecharger.coordinator import async_get_coordinators

from .conftest import answer, apply_payload, load_status
from .const import CHARGER_HOST, CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA

SERIAL = "000000"
YAML_CONFIG = {
    DOMAIN: {"chargers": [[{CONF_NAME: CHARGER_NAME, CONF_HOST: CHARGER_HOST}]]}
}
COMPONENT = Path(__file__).parent.parent / "custom_components" / "goecharger"


async def _setup_yaml(hass: HomeAssistant, config: dict = YAML_CONFIG) -> None:
    assert await async_setup_component(hass, DOMAIN, config)
    await hass.async_block_till_done()


async def _shutdown_yaml_coordinators(hass: HomeAssistant) -> None:
    """Home Assistant shuts the YAML coordinators down when it stops."""
    for coordinator in hass.data[DOMAIN]["coordinators"].values():
        await coordinator.async_shutdown()


def _unreachable(mock_charger) -> None:
    mock_charger.side_effect = aiohttp.ClientConnectionError


async def test_import(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger from configuration.yaml is moved to a config entry."""
    await _setup_yaml(hass)

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.title == CHARGER_NAME
    assert entry.unique_id == SERIAL
    assert entry.data == {
        **MOCK_CONFIG_ENTRY_DATA,
        CONF_MAX_CURRENT_LIMIT: 32,
        # Imported from configuration.yaml: API v1, as before
        "api_version": "v1",
    }
    # Same entity IDs as before, now with a device.
    entity = er.async_get(hass).async_get(f"sensor.goecharger_{CHARGER_NAME}_car_status")
    assert entity.config_entry_id == entry.entry_id
    assert entity.device_id
    assert hass.states.get(f"number.goecharger_{CHARGER_NAME}_max_current")
    # Not set up from configuration.yaml anymore.
    assert hass.data[DOMAIN]["coordinators"] == {}
    assert async_get_coordinators(hass)[CHARGER_NAME].config_entry is entry

    issue = ir.async_get(hass).async_get_issue(DOMAIN, "deprecated_yaml")
    assert issue.translation_key == "deprecated_yaml"


async def test_import_settings(hass: HomeAssistant, mock_charger) -> None:
    """Test the poll interval and correction factor are imported."""
    await _setup_yaml(
        hass,
        {
            DOMAIN: {
                CONF_SCAN_INTERVAL: 45,
                "chargers": [
                    [{
                        CONF_NAME: CHARGER_NAME,
                        CONF_HOST: CHARGER_HOST,
                        CONF_CORRECTION_FACTOR: "1.05",
                    }]
                ],
            }
        },
    )

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data[CONF_SCAN_INTERVAL] == 45
    assert entry.data[CONF_CORRECTION_FACTOR] == "1.05"
    coordinator = entry.runtime_data
    assert coordinator.update_interval == timedelta(seconds=45)


async def test_import_keeps_renamed_entity_ids(hass: HomeAssistant, mock_charger) -> None:
    """Test entity IDs changed by the user are kept."""
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{CHARGER_NAME}_car_status", suggested_object_id="my_car"
    )

    await _setup_yaml(hass)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert registry.async_get("sensor.my_car").config_entry_id == entry.entry_id
    assert hass.states.get("sensor.my_car").state == "Charger ready, no vehicle"
    assert hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_car_status") is None


async def test_import_legacy_host(hass: HomeAssistant, mock_charger) -> None:
    """Test the single charger configured with host keeps its name (serial)."""
    await _setup_yaml(hass, {DOMAIN: {CONF_HOST: CHARGER_HOST, "serial": ""}})

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.title == SERIAL
    assert hass.states.get(f"sensor.goecharger_{SERIAL}_car_status")


async def test_already_imported(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger imported before is not imported or set up again."""
    MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, unique_id=SERIAL,
        data=MOCK_CONFIG_ENTRY_DATA,
    ).add_to_hass(hass)

    with patch(
        "homeassistant.config_entries.ConfigEntriesFlowManager.async_init"
    ) as flow:
        await _setup_yaml(hass)

    flow.assert_not_called()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert hass.data[DOMAIN]["coordinators"] == {}
    assert hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_car_status")
    assert ir.async_get(hass).async_get_issue(DOMAIN, "deprecated_yaml")


async def test_import_cannot_connect(hass: HomeAssistant, mock_charger) -> None:
    """Test an unreachable charger is set up from configuration.yaml as before."""
    _unreachable(mock_charger)

    await _setup_yaml(hass)

    assert hass.config_entries.async_entries(DOMAIN) == []
    coordinator = hass.data[DOMAIN]["coordinators"][CHARGER_NAME]
    assert coordinator.config_entry is None
    for entity_id in (
        f"sensor.goecharger_{CHARGER_NAME}_car_status",
        f"switch.goecharger_{CHARGER_NAME}_allow_charging",
        f"number.goecharger_{CHARGER_NAME}_max_current",
        f"select.goecharger_{CHARGER_NAME}_cable_lock_mode",
    ):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id

    issues = ir.async_get(hass)
    issue = issues.async_get_issue(DOMAIN, f"yaml_import_failed_{CHARGER_NAME}")
    assert issue.translation_key == "yaml_import_cannot_connect"
    assert issue.translation_placeholders == {
        "charger_name": CHARGER_NAME,
        "host": CHARGER_HOST,
    }
    assert issues.async_get_issue(DOMAIN, "deprecated_yaml") is None

    await _shutdown_yaml_coordinators(hass)


async def test_import_cannot_connect_services(hass: HomeAssistant, mock_charger) -> None:
    """Test the services still reach a charger set up from configuration.yaml."""
    _unreachable(mock_charger)
    await _setup_yaml(hass)

    status = load_status(FIXTURE_IDLE)

    def fake_get(url, *args, **kwargs):
        return answer(apply_payload(status, url))

    mock_charger.side_effect = fake_get
    await hass.services.async_call(
        DOMAIN, "set_max_current",
        {"charger_name": CHARGER_NAME, "max_current": 10}, blocking=True,
    )
    assert any("amx=10" in call.args[0] for call in mock_charger.call_args_list)

    await _shutdown_yaml_coordinators(hass)


async def test_import_already_configured(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger set up in the UI under another name is not imported."""
    other = MockConfigEntry(
        domain=DOMAIN, title="other", unique_id=SERIAL,
        data={**MOCK_CONFIG_ENTRY_DATA, CONF_NAME: "other"},
    )
    other.add_to_hass(hass)

    await _setup_yaml(hass)

    assert hass.config_entries.async_entries(DOMAIN) == [other]
    assert CHARGER_NAME in hass.data[DOMAIN]["coordinators"]
    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, f"yaml_import_failed_{CHARGER_NAME}"
    )
    assert issue.translation_key == "yaml_import_already_configured"

    await _shutdown_yaml_coordinators(hass)


async def test_failed_import_issue_removed(hass: HomeAssistant, mock_charger) -> None:
    """Test the issue of a failed import is removed once it worked."""
    ir.async_create_issue(
        hass, DOMAIN, f"yaml_import_failed_{CHARGER_NAME}",
        is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key="yaml_import_cannot_connect",
    )

    await _setup_yaml(hass)

    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"yaml_import_failed_{CHARGER_NAME}") is None
    assert issues.async_get_issue(DOMAIN, "deprecated_yaml")


async def test_no_yaml_chargers(hass: HomeAssistant, mock_charger) -> None:
    """Test nothing is imported without chargers in configuration.yaml."""
    await _setup_yaml(hass, {DOMAIN: {}})

    assert hass.config_entries.async_entries(DOMAIN) == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, "deprecated_yaml") is None


@pytest.mark.parametrize("language", ["en", "de"])
def test_issue_translations(language: str) -> None:
    """Test every issue has a text with the placeholders the code passes."""
    issues = json.loads(
        (COMPONENT / "translations" / f"{language}.json").read_text(encoding="utf-8")
    )["issues"]

    def placeholders(text: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    assert set(issues) == {
        "deprecated_yaml",
        "yaml_import_cannot_connect",
        "yaml_import_already_configured",
        "api_v2_available",
        "api_not_available",
    }
    for key, names in (
        ("api_v2_available", {"charger_name"}),
        ("api_not_available", {"charger_name", "api", "other_api"}),
    ):
        step = issues[key]["fix_flow"]["step"]["init"]
        assert placeholders(issues[key]["title"]) <= names
        assert placeholders(step["description"]) == names
    assert placeholders(issues["deprecated_yaml"]["description"]) == set()
    for key in ("yaml_import_cannot_connect", "yaml_import_already_configured"):
        assert placeholders(issues[key]["description"]) == {"charger_name", "host"}
        assert placeholders(issues[key]["title"]) == {"charger_name"}


@pytest.mark.parametrize(("factor", "expected"), [("1.5", 1.5), ("abc", 1.0)])
async def test_import_cannot_connect_correction_factor(
    hass: HomeAssistant, mock_charger, caplog, factor: str, expected: float
) -> None:
    """Test the corrected sensors of a charger set up from configuration.yaml.

    The correction factor is text in configuration.yaml; an invalid one is
    treated as 1.0.
    """
    _unreachable(mock_charger)
    await _setup_yaml(
        hass,
        {
            DOMAIN: {
                "chargers": [
                    [
                        {
                            CONF_NAME: CHARGER_NAME,
                            CONF_HOST: CHARGER_HOST,
                            CONF_CORRECTION_FACTOR: factor,
                        }
                    ]
                ]
            }
        },
    )

    # The charger answers again
    status = load_status(FIXTURE_IDLE)
    mock_charger.side_effect = lambda url, *args, **kwargs: answer(status)
    await hass.data[DOMAIN]["coordinators"][CHARGER_NAME].async_refresh()
    await hass.async_block_till_done()

    def value(key: str) -> float:
        return float(hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}").state)

    assert value("energy_total_corrected") == pytest.approx(value("energy_total") * expected)
    assert value("current_session_charged_energy_corrected") == pytest.approx(
        value("current_session_charged_energy") * expected
    )
    assert ("can't parse correctionFactor" in caplog.text) is (factor == "abc")

    await _shutdown_yaml_coordinators(hass)
