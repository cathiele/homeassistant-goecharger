"""Tests for the go-eCharger config flow."""

from unittest.mock import MagicMock

import aiohttp
import pytest

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import (
    CONF_MAX_CURRENT_LIMIT,
    CONF_NAME,
    DOMAIN,
)

from .conftest import answer, charger_error, load_status
from .const import CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA

# Serial number in the recorded (anonymized) status fixtures.
SERIAL = "000000"


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_user_flow_creates_entry(hass: HomeAssistant, mock_charger) -> None:
    """Test the user step checks the charger and creates a config entry."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == CHARGER_NAME
    # 32 A unless the user limits it to 16 A.
    # 32 A and the API v2 if the charger has it, unless the user chooses.
    assert result["data"] == {
        **MOCK_CONFIG_ENTRY_DATA, CONF_MAX_CURRENT_LIMIT: 32, "api_version": "auto"
    }
    assert result["result"].unique_id == SERIAL


async def test_user_flow_max_current_limit(hass: HomeAssistant, mock_charger) -> None:
    """Test a 16 A charger can be set up."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MOCK_CONFIG_ENTRY_DATA, CONF_MAX_CURRENT_LIMIT: "16"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_MAX_CURRENT_LIMIT] == 16


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientConnectionError,
        TimeoutError,
        ValueError("Expecting value"),
    ],
)
async def test_user_flow_cannot_connect(
    hass: HomeAssistant, mock_charger, error
) -> None:
    """Test the form is shown again when the charger cannot be reached."""
    result = await _start(hass)

    with charger_error(error):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_CONFIG_ENTRY_DATA
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    # Recovers once the charger is reachable.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(hass: HomeAssistant, mock_charger) -> None:
    """Test the same charger cannot be added twice."""
    MockConfigEntry(
        domain=DOMAIN, title="other", unique_id=SERIAL,
        data={**MOCK_CONFIG_ENTRY_DATA, CONF_NAME: "other"},
    ).add_to_hass(hass)

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_user_flow_name_exists(hass: HomeAssistant, mock_charger) -> None:
    """Test two chargers cannot share a name (it is used in the entity IDs)."""
    MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, unique_id="other-serial",
        data={**MOCK_CONFIG_ENTRY_DATA, CONF_HOST: "192.168.1.11"},
    ).add_to_hass(hass)

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_NAME: "name_exists"}


async def test_existing_entry_gets_serial_as_unique_id(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test entries created before the check get the serial number."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert entry.unique_id is None

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.unique_id == SERIAL


async def test_duplicate_existing_entries_keep_working(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test a second entry for the same charger is not changed or broken."""
    first = MockConfigEntry(
        domain=DOMAIN, title="first", unique_id=SERIAL,
        data={**MOCK_CONFIG_ENTRY_DATA, CONF_NAME: "first"},
    )
    second = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    first.add_to_hass(hass)
    second.add_to_hass(hass)

    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()

    assert second.unique_id is None
    assert hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_car_status")


async def _setup_entry(hass: HomeAssistant, unique_id: str | None = SERIAL):
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, unique_id=unique_id,
        data=MOCK_CONFIG_ENTRY_DATA,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


NEW_HOST = "192.168.1.20"


def _answer_new_host(mock_charger) -> None:
    """Let the charger answer at its new address too."""
    status = load_status(FIXTURE_IDLE)

    def fake_get(url, *args, **kwargs):
        response = MagicMock()
        response.json.return_value = status
        return response

    mock_charger.side_effect = fake_get


RECONFIGURE_INPUT = {
    CONF_HOST: NEW_HOST,
    CONF_SCAN_INTERVAL: 30,
    "correction_factor": "1.1",
    CONF_MAX_CURRENT_LIMIT: "16",
    "api_version": "v1",
}


@pytest.mark.parametrize("unique_id", [SERIAL, None])
async def test_reconfigure(
    hass: HomeAssistant, mock_charger, unique_id: str | None
) -> None:
    """Test the address and settings can be changed, but not the name."""
    entry = await _setup_entry(hass, unique_id)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert CONF_NAME not in result["data_schema"].schema

    _answer_new_host(mock_charger)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )
    await hass.async_block_till_done()
    # The new address was checked and is used after the reload.
    assert mock_charger.call_args.args[0] == f"http://{NEW_HOST}/status"

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {
        **MOCK_CONFIG_ENTRY_DATA,
        **RECONFIGURE_INPUT,
        CONF_MAX_CURRENT_LIMIT: 16,
    }
    assert entry.title == CHARGER_NAME
    # Reloaded with the new limit.
    state = hass.states.get(f"number.goecharger_{CHARGER_NAME}_absolute_max_current")
    assert state.attributes["max"] == 16


async def test_reconfigure_shows_current_values(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test the form is filled with the current settings."""
    entry = await _setup_entry(hass)

    result = await entry.start_reconfigure_flow(hass)

    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
    }
    assert suggested[CONF_HOST] == MOCK_CONFIG_ENTRY_DATA[CONF_HOST]
    # Entries without the setting allow 32 A.
    assert suggested[CONF_MAX_CURRENT_LIMIT] == "32"


async def test_user_flow_not_a_charger(hass: HomeAssistant, mock_charger) -> None:
    """Test a device that answers without the state of a car is not added."""
    result = await _start(hass)

    with charger_error(lambda url: answer({"fwv": "60.6"})):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MOCK_CONFIG_ENTRY_DATA
        )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reconfigure_cannot_connect(hass: HomeAssistant, mock_charger) -> None:
    """Test the form is shown again when the charger cannot be reached."""
    entry = await _setup_entry(hass)
    result = await entry.start_reconfigure_flow(hass)

    with charger_error(aiohttp.ClientConnectionError):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], RECONFIGURE_INPUT
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data == MOCK_CONFIG_ENTRY_DATA


async def test_reconfigure_wrong_charger(hass: HomeAssistant, mock_charger) -> None:
    """Test the address cannot be changed to another charger."""
    entry = await _setup_entry(hass, "other-serial")
    result = await entry.start_reconfigure_flow(hass)
    _answer_new_host(mock_charger)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], RECONFIGURE_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_charger"
    assert entry.data == MOCK_CONFIG_ENTRY_DATA
