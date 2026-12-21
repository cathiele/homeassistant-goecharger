"""Tests for the go-eCharger config flow."""

from unittest.mock import patch

import pytest
import requests

from homeassistant import config_entries
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import CONF_NAME, DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA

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
    assert result["data"] == MOCK_CONFIG_ENTRY_DATA
    assert result["result"].unique_id == SERIAL


@pytest.mark.parametrize(
    "error",
    [
        requests.exceptions.ConnectionError,
        requests.exceptions.ReadTimeout,
        ValueError("Expecting value"),
    ],
)
async def test_user_flow_cannot_connect(
    hass: HomeAssistant, mock_charger, error
) -> None:
    """Test the form is shown again when the charger cannot be reached."""
    result = await _start(hass)

    with patch("goecharger.goecharger.requests.get", side_effect=error):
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
