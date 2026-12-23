"""Tests for the go-eCharger data update."""

from datetime import timedelta
from unittest.mock import MagicMock

import aiohttp
import pytest

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import CONF_NAME, DOMAIN
from custom_components.goecharger.coordinator import async_get_coordinators

from .conftest import charger_error, load_status
from .const import CHARGER_HOST, CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA


@pytest.mark.parametrize(
    ("scan_interval", "expected"),
    [(20, 20), (60, 60), (5, 10), (None, 20), ("x", 20)],
)
async def test_scan_interval_from_config_entry(
    hass: HomeAssistant, mock_charger, scan_interval, expected: int
) -> None:
    """Test the configured scan interval is used, at least 10 seconds."""
    data = {**MOCK_CONFIG_ENTRY_DATA, CONF_SCAN_INTERVAL: scan_interval}
    entry = MockConfigEntry(domain=DOMAIN, title=CHARGER_NAME, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    coordinator = entry.runtime_data
    assert coordinator.config_entry is entry
    assert async_get_coordinators(hass) == {CHARGER_NAME: coordinator}
    assert coordinator.update_interval == timedelta(seconds=expected)


async def test_chargers_are_updated_independently(hass: HomeAssistant) -> None:
    """Test an unreachable charger does not affect another charger."""
    status = load_status(FIXTURE_IDLE)
    other_host = "192.168.1.11"

    def fake_get(url, *args, **kwargs):
        if url.startswith(f"http://{other_host}/"):
            raise aiohttp.ClientConnectionError
        response = MagicMock()
        response.json.return_value = status
        return response

    with charger_error(fake_get):
        assert await async_setup_component(
            hass,
            DOMAIN,
            {
                DOMAIN: {
                    "chargers": [
                        [{CONF_NAME: "charger1", CONF_HOST: CHARGER_HOST}],
                        [{CONF_NAME: "charger2", CONF_HOST: other_host}],
                    ]
                }
            },
        )
        await hass.async_block_till_done()

    assert (
        hass.states.get("sensor.goecharger_charger1_car_status").state
        == "Charger ready, no vehicle"
    )
    assert (
        hass.states.get("sensor.goecharger_charger2_car_status").state
        == STATE_UNAVAILABLE
    )
    # charger1 was imported into a config entry; charger2 was not reachable
    # and is set up from configuration.yaml, without config entry.
    coordinators = async_get_coordinators(hass)
    assert coordinators["charger1"].config_entry is not None
    assert coordinators["charger2"].config_entry is None
    # Home Assistant shuts the coordinators from configuration.yaml down
    # when it stops; the test stops before.
    await coordinators["charger2"].async_shutdown()
