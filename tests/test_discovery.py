"""Tests for finding chargers in the network (zeroconf / mDNS)."""

from ipaddress import ip_address

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import (
    CONF_API_VERSION,
    CONF_CORRECTION_FACTOR,
    CONF_MAX_CURRENT_LIMIT,
    CONF_NAME,
    DOMAIN,
)

from .conftest import charger_error
from .const import CHARGER_HOST, CHARGER_NAME, MOCK_CONFIG_ENTRY_DATA

# Serial number in the recorded (anonymized) status fixtures
SERIAL = "000000"


def _info(host: str = CHARGER_HOST, port: int | None = 80, **properties) -> ZeroconfServiceInfo:
    """Return the announcement of a charger, as recorded from firmware 60.6."""
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(host)],
        port=port,
        hostname=f"go-echarger_{SERIAL}.local.",
        type="_http._tcp.local.",
        name="Garage._http._tcp.local.",
        properties={
            "serial": SERIAL,
            "friendly_name": "Garage",
            "manufacturer": "go-e",
            "devicefamily": "goecharger",
            "devicetype": "go-eCharger_V4",
            "version": "60.6",
            "protocol": "2",
            "proto": "4",
            **properties,
        },
    )


async def _discover(hass: HomeAssistant, info: ZeroconfServiceInfo | None = None):
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_ZEROCONF},
        data=info or _info(),
    )


def _entry(hass: HomeAssistant, host: str, unique_id: str | None = SERIAL) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=CHARGER_NAME,
        unique_id=unique_id,
        data={**MOCK_CONFIG_ENTRY_DATA, CONF_HOST: host},
    )
    entry.add_to_hass(hass)
    return entry


async def test_discovery_adds_charger(hass: HomeAssistant, mock_charger) -> None:
    """Test a found charger is added with its name and default settings."""
    result = await _discover(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"] == {"host": CHARGER_HOST}
    # The name of the charger in the go-e app is suggested.
    name = next(iter(result["data_schema"].schema))
    assert name.description["suggested_value"] == "Garage"
    flows = hass.config_entries.flow.async_progress()
    assert flows[0]["context"]["title_placeholders"] == {"name": "Garage"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "garage"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "garage"
    assert result["data"] == {
        CONF_HOST: CHARGER_HOST,
        CONF_NAME: "garage",
        CONF_SCAN_INTERVAL: 20,
        CONF_CORRECTION_FACTOR: "1.0",
        CONF_MAX_CURRENT_LIMIT: 32,
        CONF_API_VERSION: "auto",
    }
    assert result["result"].unique_id == SERIAL
    assert hass.states.get("sensor.goecharger_garage_car_status")


async def test_discovery_other_port(hass: HomeAssistant, mock_charger) -> None:
    """Test a port other than 80 is kept in the address."""
    result = await _discover(hass, _info(port=8080))

    assert result["description_placeholders"] == {"host": f"{CHARGER_HOST}:8080"}


async def test_discovery_already_configured(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger that is set up already is not offered again."""
    entry = _entry(hass, CHARGER_HOST)

    result = await _discover(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == CHARGER_HOST


async def test_discovery_updates_ip_address(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger set up with an IP address gets its new address."""
    entry = _entry(hass, "192.168.1.99")

    result = await _discover(hass)
    await hass.async_block_till_done()

    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == CHARGER_HOST
    # Reloaded: the charger answers at the new address.
    assert entry.state is config_entries.ConfigEntryState.LOADED


@pytest.mark.parametrize("host", ["go-echarger.fritz.box", "192.168.1.99:8080"])
async def test_discovery_keeps_hostname(hass: HomeAssistant, mock_charger, host: str) -> None:
    """Test a hostname (or an address with port) is not replaced."""
    entry = _entry(hass, host)

    result = await _discover(hass)

    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == host


async def test_discovery_entry_without_unique_id(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger set up without a serial number is not offered again."""
    _entry(hass, CHARGER_HOST, unique_id=None)

    result = await _discover(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_discovery_only_once(hass: HomeAssistant, mock_charger) -> None:
    """Test a charger announced twice is offered once."""
    await _discover(hass)

    result = await _discover(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_in_progress"


@pytest.mark.parametrize(
    ("info", "reason"),
    [
        (_info(serial=""), "not_goecharger"),
        (_info(host="fe80::1"), "not_ipv4_address"),
    ],
)
async def test_discovery_ignored(
    hass: HomeAssistant, mock_charger, info: ZeroconfServiceInfo, reason: str
) -> None:
    """Test announcements without serial number or with IPv6 are ignored."""
    result = await _discover(hass, info)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_discovery_cannot_connect(hass: HomeAssistant, mock_charger) -> None:
    """Test the form is shown again when the charger does not answer."""
    result = await _discover(hass)

    with charger_error(aiohttp.ClientConnectionError):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_NAME: "garage"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_discovery_name_exists(hass: HomeAssistant, mock_charger) -> None:
    """Test the name must be unique."""
    _entry(hass, "192.168.1.50", unique_id="other")
    result = await _discover(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: CHARGER_NAME}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_NAME: "name_exists"}


async def test_discovery_serial_of_api_wins(hass: HomeAssistant, mock_charger) -> None:
    """Test the serial number of the API is used if the announcement differs."""
    _entry(hass, "go-echarger.fritz.box")  # serial number of the API
    result = await _discover(hass, _info(serial="999999"))

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "garage"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_discovery_updates_ip_address_with_port(
    hass: HomeAssistant, mock_charger
) -> None:
    """Test an address with the same port as announced is updated too."""
    entry = _entry(hass, "192.168.1.99:8080")

    await _discover(hass, _info(port=8080))

    assert entry.data[CONF_HOST] == f"{CHARGER_HOST}:8080"
