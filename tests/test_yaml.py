"""Tests for setting up the go-eCharger integration from YAML."""

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_HOST


async def test_yaml_host_without_serial_does_not_block(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test the serial number is read without blocking the event loop."""
    assert await async_setup_component(
        hass, DOMAIN, {DOMAIN: {"host": CHARGER_HOST, "serial": ""}}
    )
    await hass.async_block_till_done()

    # aiogoecharger uses the HTTP session of Home Assistant (asyncio).
    assert mock_charger.call_args_list[0].args[0] == f"http://{CHARGER_HOST}/status"
