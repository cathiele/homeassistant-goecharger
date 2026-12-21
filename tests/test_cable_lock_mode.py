"""Tests for the go-eCharger set_cable_lock_mode service."""

import pytest

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_HOST, CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA


@pytest.mark.parametrize(
    ("cable_lock_mode", "payload"),
    [(0, "ust=0"), (1, "ust=1"), (2, "ust=2"), ("0", "ust=0"), ("1", "ust=1"), ("2", "ust=2")],
)
async def test_set_cable_lock_mode(
    hass: HomeAssistant, mock_charger, cable_lock_mode, payload: str
) -> None:
    """Test the cable lock mode is sent for int and string input."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        DOMAIN,
        "set_cable_lock_mode",
        {"charger_name": CHARGER_NAME, "cable_lock_mode": cable_lock_mode},
        blocking=True,
    )

    urls = [call.args[0] for call in mock_charger.call_args_list]
    assert f"http://{CHARGER_HOST}/mqtt?payload={payload}" in urls
