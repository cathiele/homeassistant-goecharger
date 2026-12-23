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

# PV surplus data from Home Assistant sensors, sent to the charger (ids,
# API v2, beta). Grid and battery: one sensor with a sign ("single") or two
# sensors with positive values ("split").
CONF_PV_DATA = "pv_data"
CONF_GRID_MODE = "grid_mode"
CONF_GRID_POWER = "grid_power"
CONF_GRID_INVERT = "grid_invert"
CONF_GRID_IMPORT = "grid_import"
CONF_GRID_EXPORT = "grid_export"
CONF_BATTERY_MODE = "battery_mode"
CONF_BATTERY_POWER = "battery_power"
CONF_BATTERY_INVERT = "battery_invert"
CONF_BATTERY_CHARGE = "battery_charge"
CONF_BATTERY_DISCHARGE = "battery_discharge"
CONF_PV_POWER = "pv_power"
MODE_NONE = "none"
MODE_SINGLE = "single"
MODE_SPLIT = "split"
