DOMAIN = "goecharger"
CONF_NAME = "name"
CONF_SERIAL = "serial"
CONF_CHARGERS = "chargers"
CONF_CORRECTION_FACTOR = "correction_factor"
# Highest current the charger supports: 16 A (11 kW) or 32 A (22 kW)
CONF_MAX_CURRENT_LIMIT = "max_current_limit"
DEFAULT_MAX_CURRENT_LIMIT = 32
CHARGER_API = "charger_api"
# API of the charger: "auto" (API v2 if the charger has it), "v1" or "v2".
# Entries created before the setting use the API v1, as before.
CONF_API_VERSION = "api_version"
API_AUTO = "auto"
API_V1 = "v1"
API_V2 = "v2"
DEFAULT_API_VERSION = API_AUTO
EXISTING_ENTRY_API_VERSION = API_V1
