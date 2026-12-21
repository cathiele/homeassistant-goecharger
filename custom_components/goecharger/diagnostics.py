"""Diagnostics for go-eCharger."""

import re

import requests

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_NAME, DOMAIN

# Mapped status (as shown by the sensors) and config entry data.
TO_REDACT = {CONF_HOST, "serial_number", "wifi_ssid"}

# Raw API v1 /status response: same rules and placeholders as
# script/record_status.py, so "fixture" can be saved as a test fixture.
RAW_REDACT = {
    "sse": "000000",  # serial number
    "wss": "SSID",  # Wi-Fi network name
    "wke": "********",  # Wi-Fi password
    "wak": "********",  # hotspot / access key
    "mcs": "",  # MQTT/cloud server
    "mcu": "",  # MQTT/cloud user
    "mck": "",  # MQTT/cloud key
}
# RFID card IDs (rca, rcr, rcd, rc1..rc9) and card names (rna, rnm, rne, rn1..rn9)
CARD_KEY = re.compile(r"^r[cn][a-z0-9]$")
SECRET_KEY = re.compile(r"(pass|pwd|key|token|secret)", re.IGNORECASE)


def anonymize_raw_status(status: dict) -> dict:
    """Return the status without personal data, like record_status.py."""
    result = {}
    for key, value in status.items():
        if key in RAW_REDACT:
            result[key] = RAW_REDACT[key]
        elif CARD_KEY.match(key) and value not in ("", None):
            result[key] = "REDACTED"
        elif SECRET_KEY.search(key):
            result[key] = "********"
        else:
            result[key] = value
    return result


def _request_fixture(host: str) -> dict:
    """Return the raw status in the format of tests/fixtures/."""
    try:
        response = requests.get(f"http://{host}/status", timeout=10)
        status = response.json()
    except (requests.exceptions.RequestException, ValueError) as err:
        return {"error": f"{type(err).__name__}: {err}"}
    if not isinstance(status, dict):
        return {"error": f"Unexpected response: {type(status).__name__}"}
    return {
        "_meta": {
            # API v1 does not report the hardware version: fill in v2, v3, ...
            "hardware": "unknown",
            "firmware": str(status.get("fwv", "unknown")),
            "label": "diagnostics",
            "recorded": dt_util.now().date().isoformat(),
            "source": "GET /status (API v1), anonymized by Home Assistant diagnostics",
        },
        "status": anonymize_raw_status(status),
    }


def _hide_host(text: str, host: str) -> str:
    # Error messages of requests contain the URL of the charger.
    return text.replace(host, "**REDACTED**")


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    """Return diagnostics for a config entry."""
    coordinator = hass.data[DOMAIN]["coordinators"][entry.data[CONF_NAME]]
    host = entry.data[CONF_HOST]
    fixture = await hass.async_add_executor_job(_request_fixture, host)
    if "error" in fixture:
        fixture["error"] = _hide_host(fixture["error"], host)
    last_writes = [
        {**write, "result": _hide_host(write["result"], host)}
        for write in coordinator.api.writes
    ]
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "update_interval": str(coordinator.update_interval),
        },
        "status": async_redact_data(coordinator.data or {}, TO_REDACT),
        # Settings written by services and the switch since the start of
        # Home Assistant, newest last.
        "last_writes": last_writes,
        "fixture": fixture,
    }
