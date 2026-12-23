"""Edge cases of the setup, the repairs and the diagnostics."""

from unittest.mock import MagicMock

import pytest
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger import number, select, sensor, switch
from custom_components.goecharger.const import CONF_CHARGERS, CONF_NAME, DOMAIN
from custom_components.goecharger.diagnostics import REDACTED, anonymize_any_status

from .conftest import answer, load_status
from .const import CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA


async def _setup(hass: HomeAssistant, **data) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data={**MOCK_CONFIG_ENTRY_DATA, **data}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _value(hass: HomeAssistant, key: str) -> float:
    return float(hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}").state)


# --- platforms ---


@pytest.mark.parametrize("platform", [sensor, number, select, switch])
async def test_platform_without_discovery_info(hass: HomeAssistant, platform) -> None:
    """A platform in configuration.yaml without charger adds nothing."""
    add = MagicMock()

    await platform.async_setup_platform(hass, {}, add, None)

    add.assert_not_called()


async def test_invalid_correction_factor(hass: HomeAssistant, mock_charger) -> None:
    """An invalid correction factor of an entry is treated as 1.0."""
    await _setup(hass, correction_factor="abc")

    assert _value(hass, "energy_total_corrected") == _value(hass, "energy_total")


async def test_yaml_sensors_with_correction_factor(
    hass: HomeAssistant, mock_charger
) -> None:
    """The sensors of a charger from configuration.yaml use its correction factor."""
    entry = await _setup(hass)
    hass.data[DOMAIN]["coordinators"] = {"yaml": entry.runtime_data}
    add = MagicMock()

    await sensor.async_setup_platform(
        hass,
        {},
        add,
        {CONF_CHARGERS: [[{CONF_NAME: "yaml", "correction_factor": 1.5}]]},
    )

    entities = add.call_args.args[0]
    assert entities
    assert {entity.correctionFactor for entity in entities} == {1.5}


# --- config flow ---


async def test_user_flow_answer_without_car_state(hass: HomeAssistant, mock_charger) -> None:
    """A device that answers, but not with the state of a car, is not added."""
    status = {**load_status(FIXTURE_IDLE), "car": "9"}
    mock_charger.side_effect = lambda url, *args, **kwargs: answer(status)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# --- repairs ---


async def _start_fix(hass: HomeAssistant, entry_id: str):
    issue_id = f"api_v2_available_{entry_id}"
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="api_v2_available",
        translation_placeholders={"charger_name": CHARGER_NAME},
        data={"entry_id": entry_id},
    )
    assert await async_setup_component(hass, "repairs", {})
    manager = repairs_flow_manager(hass)
    return manager, await manager.async_init(DOMAIN, data={"issue_id": issue_id})


async def test_repair_of_removed_charger(hass: HomeAssistant) -> None:
    """The repair of a charger that was removed is aborted."""
    assert await async_setup_component(hass, DOMAIN, {})
    _, result = await _start_fix(hass, "removed")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_removed"


async def test_repair_charger_removed_meanwhile(hass: HomeAssistant, mock_charger) -> None:
    """The charger is removed while the repair is open: nothing is saved."""
    entry = await _setup(hass)
    manager, result = await _start_fix(hass, entry.entry_id)
    assert result["type"] is FlowResultType.MENU

    assert await hass.config_entries.async_remove(entry.entry_id)
    result = await manager.async_configure(result["flow_id"], {"next_step_id": "use_auto"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "entry_removed"


# --- diagnostics ---


def test_anonymize_serial_number_everywhere() -> None:
    """The serial number is replaced in texts, lists and objects."""
    result = anonymize_any_status(
        {
            "sse": "123456",
            "mtp": "go-eCharger/123456",
            "topics": ["go-eCharger/123456/status", 3],
            "mqtt": {"topic": "go-eCharger/123456", "port": 1883},
            "wke": "secret",
            "rna": None,
            "url": "http://192.0.2.1/x",
            "amp": 16,
        }
    )

    assert result == {
        "sse": "000000",
        "mtp": "go-eCharger/000000",
        "topics": ["go-eCharger/000000/status", 3],
        "mqtt": {"topic": "go-eCharger/000000", "port": 1883},
        "wke": REDACTED,
        "rna": None,
        "url": REDACTED,
        "amp": 16,
    }
