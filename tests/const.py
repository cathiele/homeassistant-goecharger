"""Constants for go-eCharger tests."""

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL

from custom_components.goecharger.const import CONF_CORRECTION_FACTOR, CONF_NAME

CHARGER_NAME = "charger1"
CHARGER_HOST = "192.168.1.10"

MOCK_CONFIG_ENTRY_DATA = {
    CONF_HOST: CHARGER_HOST,
    CONF_NAME: CHARGER_NAME,
    CONF_SCAN_INTERVAL: 20,
    CONF_CORRECTION_FACTOR: "1.0",
}

# Status responses recorded from real chargers, see tests/fixtures/.
FIXTURE_IDLE = "status_v3_fw60.6_idle.json"
FIXTURE_CONNECTED = "status_v3_fw60.6_connected.json"
FIXTURE_CHARGING = "status_v3_fw60.6_charging.json"
FIXTURE_CHARGING_10A = "status_v3_fw60.6_charging_amx10.json"
