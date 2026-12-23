"""Diagnostics for go-eCharger."""

import json
import re

from typing import Any

from aiogoecharger import ApiVersion, GoeCharger, GoeChargerError

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import CONF_API_VERSION
from .coordinator import api_version_of, create_api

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


def anonymize_raw_status(status: dict[str, Any]) -> dict[str, Any]:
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


async def _async_request_fixture(api: GoeCharger) -> dict[str, Any]:
    """Return the raw status in the format of tests/fixtures/."""
    try:
        status = await api.async_get_raw_status()
    except GoeChargerError as err:
        return {"error": f"{type(err).__name__}: {err}"}
    return {
        "_meta": {
            # API v1 does not report the hardware version: fill in v2, v3, ...
            "hardware": "unknown",
            "firmware": str(status.get("fwv", "unknown")),
            "label": "diagnostics",
            "recorded": dt_util.now().date().isoformat(),
            "source": f"API {api.api_version}, anonymized by Home Assistant diagnostics",
        },
        # The status of the API v2 has more personal data
        "status": (
            anonymize_raw_status(status)
            if api.api_version is ApiVersion.V1
            else anonymize_any_status(status)
        ),
    }


# Raw status of the API v2, anonymized like scripts/record_status.py of
# aiogoecharger.
REDACTED = "**REDACTED**"
SERIAL = "000000"
SECRET_KEYS = {
    # API v1
    "sse", "wss", "wke", "wak", "mcs", "mcu", "mck", "tme",
    *(f"rc{c}" for c in "ard456789" + "1"),
    *(f"rn{c}" for c in "amne456789" + "1"),
    # API v2
    "fna", "ccw", "wifis", "scan", "host", "hostname", "mac", "ip", "dns", "nif",
    "cak", "ocppu", "ocppck", "ocppcc", "mqcc", "msc", "mcca", "loc", "utc", "tse",
    "ocu", "cards", "data", "dll", "bssid", "ssid", "wsc", "wsm", "wsl", "wcb", "wpb",
    *(f"c{i}n" for i in range(10)),
    *(f"c{i}i" for i in range(10)),
}
# IP, MAC, URL, e-mail
PERSONAL_TEXT = re.compile(r"\d+\.\d+\.\d+\.\d+|([0-9a-f]{2}:){5}|://|@", re.IGNORECASE)


def _replace_serial(value: Any, serial: str) -> Any:
    if isinstance(value, str):
        return value.replace(serial, SERIAL)
    if isinstance(value, list):
        return [_replace_serial(item, serial) for item in value]
    if isinstance(value, dict):
        return {key: _replace_serial(item, serial) for key, item in value.items()}
    return value


def anonymize_any_status(status: dict[str, Any]) -> dict[str, Any]:
    """Return a status of API v1 or v2 without personal data."""
    result: dict[str, Any] = {}
    for key, value in status.items():
        if key == "sse":
            result[key] = SERIAL
        elif key in SECRET_KEYS or SECRET_KEY.search(key):
            result[key] = None if value is None else REDACTED
        elif isinstance(value, str) and PERSONAL_TEXT.search(value):
            result[key] = REDACTED
        elif isinstance(value, (list, dict)) and PERSONAL_TEXT.search(json.dumps(value)):
            # e.g. a list of MAC addresses
            result[key] = REDACTED
        else:
            result[key] = value
    serial = str(status.get("sse") or "")
    if len(serial) >= 4:
        result = _replace_serial(result, serial)
    return result


def _hide_host(text: str, host: str) -> str:
    # Error messages contain the address of the charger.
    return text.replace(host, "**REDACTED**")


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    # None if the charger is not set up, e.g. it could not be reached at
    # the start: the diagnostics then show the state of the entry and the
    # answer of the charger (or the error).
    coordinator = getattr(entry, "runtime_data", None)
    host = entry.data[CONF_HOST]
    api = (
        coordinator.api
        if coordinator is not None
        else create_api(hass, host, api_version_of(entry.data.get(CONF_API_VERSION)))
    )
    fixture = await _async_request_fixture(api)
    if "error" in fixture:
        fixture["error"] = _hide_host(fixture["error"], host)
    if coordinator is None:
        return {
            "entry": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
            "entry_state": entry.state.value,
            "coordinator": None,
            "status": {},
            "last_writes": [],
            "fixture": fixture,
            "api_version": str(api.api_version),
        }
    sender = coordinator.pv_data_sender
    last_writes = [
        {**write, "result": _hide_host(write["result"], host)}
        for write in coordinator.api.writes
    ]
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": async_redact_data(dict(entry.options), TO_REDACT),
        "entry_state": entry.state.value,
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "update_interval": str(coordinator.update_interval),
        },
        "status": async_redact_data(coordinator.data or {}, TO_REDACT),
        # Settings written by services and the switch since the start of
        # Home Assistant, newest last.
        "last_writes": last_writes,
        "fixture": fixture,
        # API in use and, with the API v2, the variant in kW (11 or 22)
        "api_version": str(coordinator.api.api_version),
        "variant_kw": coordinator.variant,
        # PV data sent from Home Assistant sensors (option, beta)
        "pv_data": sender.diagnostics() if sender is not None else None,
    }
