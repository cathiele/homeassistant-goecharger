"""Tests for a charger that cannot be reached."""

from unittest.mock import patch

import pytest
import requests

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


async def test_charger_unreachable_at_startup(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """Test entities are unavailable when the charger never answered."""
    with patch(
        "goecharger.goecharger.requests.get",
        side_effect=requests.exceptions.ConnectionError,
    ):
        entry = MockConfigEntry(
            domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    for entity_id in (
        f"sensor.goecharger_{CHARGER_NAME}_car_status",
        f"switch.goecharger_{CHARGER_NAME}_allow_charging",
    ):
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert "KeyError" not in caplog.text
