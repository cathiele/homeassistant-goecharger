"""Tests for the go-eCharger services."""

import pytest

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("service", "data"),
    [
        ("set_max_current", {"max_current": 10}),
        ("set_absolute_max_current", {"charger_absolute_max_current": 16}),
        ("set_cable_lock_mode", {"cable_lock_mode": 1}),
        ("set_charge_limit", {"charge_limit": 5}),
    ],
)
async def test_service_unknown_charger(
    hass: HomeAssistant,
    mock_charger,
    caplog: pytest.LogCaptureFixture,
    service: str,
    data: dict,
) -> None:
    """Test an unknown charger name is logged instead of raising NameError."""
    await _setup(hass)

    await hass.services.async_call(
        DOMAIN, service, {"charger_name": "unknown", **data}, blocking=True
    )

    assert "Charger with name 'unknown' not found!" in caplog.text
