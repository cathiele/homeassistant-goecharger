"""Tests for the go-eCharger config flow."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


async def test_user_flow_creates_entry(hass: HomeAssistant, mock_charger) -> None:
    """Test the user step shows a form and creates a config entry."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MOCK_CONFIG_ENTRY_DATA
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == CHARGER_NAME
    assert result["data"] == MOCK_CONFIG_ENTRY_DATA
