"""Tests for setting up the go-eCharger integration from YAML."""

import asyncio
from unittest.mock import MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.goecharger.const import DOMAIN

from .conftest import load_status
from .const import CHARGER_HOST, FIXTURE_IDLE


def _in_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


async def test_yaml_host_without_serial_does_not_block(hass: HomeAssistant) -> None:
    """Test the charger is not queried inside the event loop."""
    status = load_status(FIXTURE_IDLE)
    calls_in_event_loop = []

    def fake_get(url, *args, **kwargs):
        calls_in_event_loop.append(_in_event_loop())
        response = MagicMock()
        response.json.return_value = status
        return response

    with patch("goecharger.goecharger.requests.get", side_effect=fake_get):
        assert await async_setup_component(
            hass, DOMAIN, {DOMAIN: {"host": CHARGER_HOST, "serial": ""}}
        )
        await hass.async_block_till_done()

    assert calls_in_event_loop
    assert not any(calls_in_event_loop)
