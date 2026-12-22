"""The status is read right after every setting, also after several in a row."""

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import CHARGER_HOST, CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA

STATUS_URL = f"http://{CHARGER_HOST}/status"


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _status_reads(mock_charger) -> int:
    return sum(call.args[0] == STATUS_URL for call in mock_charger.call_args_list)


@pytest.mark.parametrize(
    ("domain", "service", "data"),
    [
        ("number", "set_value", {"entity_id": f"number.goecharger_{CHARGER_NAME}_max_current", "value": 10}),
        ("select", "select_option", {"entity_id": f"select.goecharger_{CHARGER_NAME}_cable_lock_mode", "option": "locked"}),
        ("switch", "turn_off", {"entity_id": f"switch.goecharger_{CHARGER_NAME}_allow_charging"}),
        (DOMAIN, "set_max_current", {"charger_name": CHARGER_NAME, "max_current": 10}),
    ],
)
async def test_status_read_after_each_setting(
    hass: HomeAssistant, mock_charger, domain, service, data
) -> None:
    """Three settings in a row: the status is read after each one.

    With a debounced refresh the second and third were shown only about 10
    seconds later.
    """
    await _setup(hass)
    await async_setup_component(hass, DOMAIN, {})

    for _ in range(3):
        reads = _status_reads(mock_charger)
        await hass.services.async_call(domain, service, data, blocking=True)
        assert _status_reads(mock_charger) > reads
