"""Tests for the go-eCharger services."""

import aiohttp
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN
from custom_components.goecharger.coordinator import async_get_coordinators

from .conftest import answer, load_status
from .const import CHARGER_HOST, CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _payloads(mock_charger) -> list[str]:
    prefix = f"http://{CHARGER_HOST}/mqtt?payload="
    return [
        call.args[0][len(prefix):]
        for call in mock_charger.call_args_list
        if call.args[0].startswith(prefix)
    ]


@pytest.mark.parametrize(
    ("service", "data", "payload"),
    [
        ("set_max_current", {"max_current": 10}, "amx=10"),
        ("set_max_current", {"max_current": "10"}, "amx=10"),
        ("set_max_current", {"max_current": 40}, "amx=32"),
        ("set_absolute_max_current", {"charger_absolute_max_current": 16}, "ama=16"),
        ("set_cable_lock_mode", {"cable_lock_mode": 2}, "ust=2"),
        ("set_charge_limit", {"charge_limit": 5}, "dwo=50"),
        ("set_charge_limit", {"charge_limit": "2.5"}, "dwo=25"),
    ],
)
@pytest.mark.parametrize("charger_name", [CHARGER_NAME, None])
async def test_service_sets_value(
    hass: HomeAssistant,
    mock_charger,
    service: str,
    data: dict,
    payload: str,
    charger_name,
) -> None:
    """Test the services send the value, to one or to all chargers."""
    await _setup(hass)
    if charger_name:
        data = {"charger_name": charger_name, **data}

    await hass.services.async_call(DOMAIN, service, data, blocking=True)

    assert payload in _payloads(mock_charger)


async def test_service_value_from_entity(hass: HomeAssistant, mock_charger) -> None:
    """Test a value can be taken from an entity, e.g. a number helper."""
    await _setup(hass)
    hass.states.async_set("input_number.max_current", "16.0")

    await hass.services.async_call(
        DOMAIN, "set_max_current", {"max_current": "input_number.max_current"},
        blocking=True,
    )

    assert "amx=16" in _payloads(mock_charger)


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
    hass: HomeAssistant, mock_charger, service: str, data: dict
) -> None:
    """Test an unknown charger name is reported to the caller."""
    await _setup(hass)

    with pytest.raises(ServiceValidationError, match='"unknown" not found') as err:
        await hass.services.async_call(
            DOMAIN, service, {"charger_name": "unknown", **data}, blocking=True
        )
    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == "charger_not_found"
    assert _payloads(mock_charger) == []


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("abc", "No valid value"),
        ("input_number.missing", "does not exist"),
        ("input_number.unavailable", "is not a valid value"),
    ],
)
async def test_service_invalid_value(
    hass: HomeAssistant, mock_charger, value: str, message: str
) -> None:
    """Test an invalid value is reported to the caller."""
    await _setup(hass)
    hass.states.async_set("input_number.unavailable", "unavailable")

    with pytest.raises(ServiceValidationError, match=message):
        await hass.services.async_call(
            DOMAIN, "set_max_current", {"max_current": value}, blocking=True
        )
    assert _payloads(mock_charger) == []


async def test_service_value_rejected(hass: HomeAssistant, mock_charger) -> None:
    """Test a setting the charger does not take is reported to the caller."""
    await _setup(hass)
    status = load_status(FIXTURE_IDLE)

    def fake_get(url, *args, **kwargs):
        # The charger answers with the status, but keeps the old value.
        return answer(status)

    mock_charger.side_effect = fake_get
    with pytest.raises(HomeAssistantError, match="amx"):
        await hass.services.async_call(
            DOMAIN, "set_max_current",
            {"charger_name": CHARGER_NAME, "max_current": 10}, blocking=True,
        )


async def test_service_charger_unreachable(hass: HomeAssistant, mock_charger) -> None:
    """Test a connection error is reported to the caller."""
    await _setup(hass)

    mock_charger.side_effect = aiohttp.ClientConnectionError
    with pytest.raises(HomeAssistantError, match=f'"{CHARGER_NAME}"'):
        await hass.services.async_call(
            DOMAIN, "set_max_current",
            {"charger_name": CHARGER_NAME, "max_current": 10}, blocking=True,
        )


async def test_service_yaml_and_ui_chargers(hass: HomeAssistant, mock_charger) -> None:
    """Test a service without charger name updates YAML and UI chargers."""
    yaml_host = "192.168.1.11"
    status = mock_charger.side_effect

    def fake_get(url, *args, **kwargs):
        return status(url.replace(yaml_host, CHARGER_HOST), *args, **kwargs)

    mock_charger.side_effect = fake_get
    assert await async_setup_component(
        hass,
        DOMAIN,
        {DOMAIN: {"chargers": [[{"name": "charger2", "host": yaml_host}]]}},
    )
    await _setup(hass)

    await hass.services.async_call(
        DOMAIN, "set_max_current", {"max_current": 10}, blocking=True
    )

    urls = [call.args[0] for call in mock_charger.call_args_list]
    assert f"http://{CHARGER_HOST}/mqtt?payload=amx=10" in urls
    assert f"http://{yaml_host}/mqtt?payload=amx=10" in urls

    # Home Assistant shuts YAML coordinators down when it stops.
    for coordinator in async_get_coordinators(hass).values():
        await coordinator.async_shutdown()
