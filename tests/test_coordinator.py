"""Tests for the go-eCharger data update."""

from unittest.mock import MagicMock, patch

import pytest

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .conftest import load_status
from .const import CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA


async def test_charger_added_during_refresh(
    hass: HomeAssistant, mock_charger, caplog: pytest.LogCaptureFixture
) -> None:
    """Test a charger added while a refresh is running does not break it."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    chargers = hass.data[DOMAIN]["api"]
    status = load_status(FIXTURE_IDLE)

    def fake_get(url, *args, **kwargs):
        # Simulate a second config entry being set up while this request
        # is running in the executor.
        chargers.setdefault("charger2", MagicMock())
        response = MagicMock()
        response.json.return_value = status
        return response

    with patch("goecharger.goecharger.requests.get", side_effect=fake_get):
        await hass.data[DOMAIN]["coordinator"].async_refresh()

    assert hass.data[DOMAIN]["coordinator"].last_update_success
    assert "dictionary changed size during iteration" not in caplog.text
