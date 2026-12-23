import ipaddress
import logging
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from aiogoecharger import ApiVersion, GoeChargerError
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .coordinator import (
    api_version_of,
    async_get_sensor_values,
    create_api,
    entry_setting,
)
from .const import (
    API_AUTO,
    API_V1,
    API_V2,
    CONF_API_VERSION,
    DEFAULT_API_VERSION,
    EXISTING_ENTRY_API_VERSION,
    DOMAIN,
    CONF_NAME,
    CONF_CORRECTION_FACTOR,
    CONF_MAX_CURRENT_LIMIT,
    DEFAULT_MAX_CURRENT_LIMIT,
    CONF_BATTERY_CHARGE,
    CONF_BATTERY_DISCHARGE,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MODE,
    CONF_BATTERY_POWER,
    CONF_GRID_EXPORT,
    CONF_GRID_IMPORT,
    CONF_GRID_INVERT,
    CONF_GRID_MODE,
    CONF_GRID_POWER,
    CONF_PV_DATA,
    CONF_PV_POWER,
    MODE_NONE,
    MODE_SINGLE,
    MODE_SPLIT,
)
from .pv_data import PV_DATA_KEYS, read_pv_data, sensor_problem
_LOGGER = logging.getLogger(__name__)


DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)
MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DOCS_URL = "https://github.com/cathiele/homeassistant-goecharger"


MAX_CURRENT_LIMIT_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=["16", "32"],
        mode=SelectSelectorMode.DROPDOWN,
        translation_key=CONF_MAX_CURRENT_LIMIT,
    )
)

API_VERSION_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[API_AUTO, API_V1, API_V2],
        mode=SelectSelectorMode.DROPDOWN,
        translation_key=CONF_API_VERSION,
    )
)

# Settings that can be changed later in the options
OPTIONS_SCHEMA: dict[vol.Marker, Any] = {
    vol.Optional(CONF_SCAN_INTERVAL, default=20): int,
    vol.Required(CONF_CORRECTION_FACTOR, default="1.0"): str,
    vol.Required(
        CONF_MAX_CURRENT_LIMIT, default=str(DEFAULT_MAX_CURRENT_LIMIT)
    ): MAX_CURRENT_LIMIT_SELECTOR,
}

# How to reach the charger: changed later with "Reconfigure"
API_SCHEMA: dict[vol.Marker, Any] = {
    vol.Required(CONF_API_VERSION, default=DEFAULT_API_VERSION): API_VERSION_SELECTOR,
}

SETTINGS_SCHEMA = {**OPTIONS_SCHEMA, **API_SCHEMA}

POWER_SENSOR_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.POWER)
)

PV_DATA_MODES_SCHEMA: dict[vol.Marker, Any] = {
    vol.Required(CONF_GRID_MODE, default=MODE_SINGLE): SelectSelector(
        SelectSelectorConfig(
            options=[MODE_SINGLE, MODE_SPLIT],
            mode=SelectSelectorMode.LIST,
            translation_key=CONF_GRID_MODE,
        )
    ),
    vol.Required(CONF_BATTERY_MODE, default=MODE_NONE): SelectSelector(
        SelectSelectorConfig(
            options=[MODE_NONE, MODE_SINGLE, MODE_SPLIT],
            mode=SelectSelectorMode.LIST,
            translation_key=CONF_BATTERY_MODE,
        )
    ),
}

# House consumption below this (in W) hints at a wrong sign
HOUSE_TOLERANCE = -100.0


def _pv_data_sensors_schema(grid_mode: str, battery_mode: str) -> dict[vol.Marker, Any]:
    """Return the sensor fields for the chosen grid and battery modes."""
    schema: dict[vol.Marker, Any] = {}
    if grid_mode == MODE_SPLIT:
        schema[vol.Required(CONF_GRID_IMPORT)] = POWER_SENSOR_SELECTOR
        schema[vol.Required(CONF_GRID_EXPORT)] = POWER_SENSOR_SELECTOR
    else:
        schema[vol.Required(CONF_GRID_POWER)] = POWER_SENSOR_SELECTOR
        schema[vol.Required(CONF_GRID_INVERT, default=False)] = bool
    schema[vol.Optional(CONF_PV_POWER)] = POWER_SENSOR_SELECTOR
    if battery_mode == MODE_SINGLE:
        schema[vol.Required(CONF_BATTERY_POWER)] = POWER_SENSOR_SELECTOR
        schema[vol.Required(CONF_BATTERY_INVERT, default=False)] = bool
    elif battery_mode == MODE_SPLIT:
        schema[vol.Required(CONF_BATTERY_CHARGE)] = POWER_SENSOR_SELECTOR
        schema[vol.Required(CONF_BATTERY_DISCHARGE)] = POWER_SENSOR_SELECTOR
    return schema


def _watts(value: float | None) -> str:
    return "–" if value is None else f"{value:.0f}"


def _form_schema(schema: dict[vol.Marker, Any]) -> Any:
    """Return the schema of a form.

    Home Assistant 2026.10 and newer types forms with probatio, older
    versions with voluptuous; at runtime both accept a voluptuous schema.
    """
    return vol.Schema(schema)


def _with_int_limit(info: dict[str, Any]) -> dict[str, Any]:
    """Store the max current limit as number (the selector returns text)."""
    if CONF_MAX_CURRENT_LIMIT not in info:
        return info
    return {**info, CONF_MAX_CURRENT_LIMIT: int(info[CONF_MAX_CURRENT_LIMIT])}


def _ip_and_port(host: str) -> tuple[str, int] | None:
    """Return IPv4 address and port of host, None for a hostname."""
    address, _, port = host.partition(":")
    try:
        ipaddress.IPv4Address(address)
        return address, int(port or 80)
    except ValueError:
        return None


class CannotConnect(Exception):
    """The charger could not be reached."""


class ApiNotSupported(Exception):
    """The charger answers, but not with the chosen API."""


async def _async_request_serial_number(
    hass: HomeAssistant, host: str, api_setting: str = API_V1
) -> str | None:
    """Return the serial number of the charger at host."""
    try:
        status = await async_get_sensor_values(
            create_api(hass, host, api_version_of(api_setting))
        )
    except (GoeChargerError, ValueError) as err:
        if api_setting != API_AUTO:
            # Does the charger answer with the other API?
            try:
                await async_get_sensor_values(create_api(hass, host))
            except (GoeChargerError, ValueError):
                pass
            else:
                raise ApiNotSupported from err
        raise CannotConnect from err
    if status["car_status"] == "unknown":
        raise CannotConnect
    return str(status.get("serial_number", "")) or None


class ConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for go-eCharger setup."""
    VERSION = 1

    # Host and name of a charger found in the network
    _discovered: dict[str, str]

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OptionsFlowHandler:
        """Return the options flow: settings that do not change the connection."""
        return OptionsFlowHandler()

    async def async_step_user(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if info is not None:
            _LOGGER.debug(info)
            if any(
                entry.data.get(CONF_NAME) == info[CONF_NAME]
                for entry in self._async_current_entries()
            ):
                errors[CONF_NAME] = "name_exists"
            else:
                try:
                    serial = await _async_request_serial_number(
                        self.hass, info[CONF_HOST], info[CONF_API_VERSION]
                    )
                except ApiNotSupported:
                    errors[CONF_API_VERSION] = "api_not_supported"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    if serial:
                        await self.async_set_unique_id(serial)
                        self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=info[CONF_NAME], data=_with_int_limit(info)
                    )

        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(
                _form_schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_NAME): str,
                        **SETTINGS_SCHEMA,
                    }
                ),
                info,
            ),
            errors=errors,
            description_placeholders={"docs_url": DOCS_URL},
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a charger found in the network (mDNS, service _http._tcp).

        The charger announces its serial number, its name and the
        manufacturer go-e. A charger that is set up already gets its new IP
        address, if it was set up with an IP address.
        """
        serial = str(discovery_info.properties.get("serial") or "")
        if not serial:
            return self.async_abort(reason="not_goecharger")
        if discovery_info.ip_address.version != 4:
            return self.async_abort(reason="not_ipv4_address")
        host = str(discovery_info.ip_address)
        if discovery_info.port not in (None, 80):
            host = f"{host}:{discovery_info.port}"

        await self.async_set_unique_id(serial)
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, serial
        )
        if entry is not None:
            old = _ip_and_port(entry.data[CONF_HOST])
            # A hostname is kept (it still finds the charger), and so is
            # another port (e.g. a proxy in between).
            new = _ip_and_port(host)
            if TYPE_CHECKING:
                # host is an IPv4 address (checked above)
                assert new is not None
            if old is not None and old != new and old[1] == new[1]:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_HOST: host}
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(reason="already_configured")
        # Set up without a unique ID (e.g. not reachable at the start)
        self._async_abort_entries_match({CONF_HOST: host})

        self._discovered = {
            CONF_HOST: host,
            CONF_NAME: str(discovery_info.properties.get("friendly_name") or ""),
        }
        self.context["title_placeholders"] = {
            "name": self._discovered[CONF_NAME] or serial
        }
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the name of a found charger and add it."""
        host = self._discovered[CONF_HOST]
        errors: dict[str, str] = {}
        if info is not None:
            if any(
                entry.data.get(CONF_NAME) == info[CONF_NAME]
                for entry in self._async_current_entries()
            ):
                errors[CONF_NAME] = "name_exists"
            else:
                try:
                    serial = await _async_request_serial_number(
                        self.hass, host, API_AUTO
                    )
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    # The serial number of the API is the unique ID, as in
                    # the manual setup.
                    if serial and serial != self.unique_id:
                        await self.async_set_unique_id(serial)
                        self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=info[CONF_NAME],
                        data={
                            CONF_HOST: host,
                            CONF_NAME: info[CONF_NAME],
                            CONF_SCAN_INTERVAL: 20,
                            CONF_CORRECTION_FACTOR: "1.0",
                            CONF_MAX_CURRENT_LIMIT: DEFAULT_MAX_CURRENT_LIMIT,
                            CONF_API_VERSION: API_AUTO,
                        },
                    )

        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema({vol.Required(CONF_NAME): str}),
                info or {CONF_NAME: self._discovered[CONF_NAME]},
            ),
            errors=errors,
            description_placeholders={"host": host},
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Import a charger from configuration.yaml.

        The entities keep their IDs: they have the same unique IDs.
        """
        try:
            serial = await _async_request_serial_number(
                self.hass, import_data[CONF_HOST]
            )
        except CannotConnect:
            return self.async_abort(reason="cannot_connect")
        if serial:
            await self.async_set_unique_id(serial)
            self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=import_data[CONF_NAME],
            data={
                **import_data,
                CONF_MAX_CURRENT_LIMIT: DEFAULT_MAX_CURRENT_LIMIT,
                # Imported from configuration.yaml: API v1, as before
                CONF_API_VERSION: API_V1,
            },
        )

    async def async_step_reconfigure(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address and the API of a charger.

        The name cannot be changed: it is part of the entity IDs. The other
        settings are in the options.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if info is not None:
            try:
                serial = await _async_request_serial_number(
                    self.hass, info[CONF_HOST], info[CONF_API_VERSION]
                )
            except ApiNotSupported:
                errors[CONF_API_VERSION] = "api_not_supported"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            else:
                if entry.unique_id and serial and serial != entry.unique_id:
                    return self.async_abort(reason="wrong_charger")
                return self.async_update_reload_and_abort(
                    entry, data_updates=_with_int_limit(info)
                )

        current = {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_API_VERSION: entry.data.get(
                CONF_API_VERSION, EXISTING_ENTRY_API_VERSION
            ),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema({vol.Required(CONF_HOST): str, **API_SCHEMA}),
                info or current,
            ),
            errors=errors,
            description_placeholders={"docs_url": DOCS_URL},
        )


class OptionsFlowHandler(config_entries.OptionsFlowWithReload):
    """Change the settings of a charger; the charger is reloaded."""

    def __init__(self) -> None:
        """Initialize the options flow."""
        # Settings of the steps so far
        self._options: dict[str, Any] = {}

    def _api_v2(self) -> bool:
        """The charger uses the API v2: PV data can be sent."""
        entry = self.config_entry
        if entry.state is ConfigEntryState.LOADED:
            return bool(entry.runtime_data.api.api_version is ApiVersion.V2)
        return bool(entry.data.get(CONF_API_VERSION) == API_V2)

    def _setting(self, key: str, default: Any = None) -> Any:
        return self._options.get(key, entry_setting(self.config_entry, key, default))

    async def async_step_init(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.config_entry
        api_v2 = self._api_v2()
        if info is not None:
            # Earlier PV data settings are kept (e.g. when switched off)
            self._options = {
                **{key: value for key, value in entry.options.items() if key in PV_DATA_KEYS},
                **_with_int_limit(info),
            }
            if api_v2 and info.get(CONF_PV_DATA):
                return await self.async_step_pv_data()
            if api_v2:
                self._options[CONF_PV_DATA] = False
            return self.async_create_entry(data=self._options)

        schema = dict(OPTIONS_SCHEMA)
        current = {
            CONF_SCAN_INTERVAL: entry_setting(entry, CONF_SCAN_INTERVAL, 20),
            CONF_CORRECTION_FACTOR: str(
                entry_setting(entry, CONF_CORRECTION_FACTOR, "1.0")
            ),
            CONF_MAX_CURRENT_LIMIT: str(
                entry_setting(entry, CONF_MAX_CURRENT_LIMIT, DEFAULT_MAX_CURRENT_LIMIT)
            ),
        }
        if api_v2:
            # PV data (ids) only with the API v2
            schema[vol.Required(CONF_PV_DATA, default=False)] = bool
            current[CONF_PV_DATA] = bool(entry_setting(entry, CONF_PV_DATA, False))
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema(schema), current
            ),
        )

    async def async_step_pv_data(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how grid and battery are measured."""
        if info is not None:
            self._options.update(info)
            return await self.async_step_pv_data_sensors()
        current = {
            CONF_GRID_MODE: self._setting(CONF_GRID_MODE, MODE_SINGLE),
            CONF_BATTERY_MODE: self._setting(CONF_BATTERY_MODE, MODE_NONE),
        }
        return self.async_show_form(
            step_id="pv_data",
            data_schema=self.add_suggested_values_to_schema(
                _form_schema(PV_DATA_MODES_SCHEMA), current
            ),
        )

    async def async_step_pv_data_sensors(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the sensors; each needs a power value now."""
        fields = _pv_data_sensors_schema(
            self._options[CONF_GRID_MODE], self._options[CONF_BATTERY_MODE]
        )
        names = [str(marker) for marker in fields]
        errors: dict[str, str] = {}
        if info is not None:
            for key in names:
                if key in (CONF_GRID_INVERT, CONF_BATTERY_INVERT) or not info.get(key):
                    continue
                if problem := sensor_problem(self.hass, info[key]):
                    errors[key] = problem
            if not errors:
                # Sensors of the other modes are not kept
                for key in PV_DATA_KEYS:
                    if key not in (CONF_PV_DATA, CONF_GRID_MODE, CONF_BATTERY_MODE):
                        self._options.pop(key, None)
                self._options.update(info)
                return await self.async_step_pv_data_check()
        current = info or {
            key: value
            for key in names
            if (value := self._setting(key)) is not None
        }
        return self.async_show_form(
            step_id="pv_data_sensors",
            data_schema=self.add_suggested_values_to_schema(_form_schema(fields), current),
            errors=errors,
        )

    async def async_step_pv_data_check(
        self, info: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show how the current values are read; save on confirmation."""
        if info is not None:
            self._options[CONF_PV_DATA] = True
            return self.async_create_entry(data=self._options)
        data = read_pv_data(self.hass, self._options)
        errors: dict[str, str] = {}
        if data is not None and data.house < HOUSE_TOLERANCE:
            # Informational: saving again keeps the settings
            errors["base"] = "check_signs"
        return self.async_show_form(
            step_id="pv_data_check",
            data_schema=_form_schema({}),
            errors=errors,
            description_placeholders={
                "grid": _watts(data.grid if data else None),
                "pv": _watts(data.pv if data else None),
                "battery": _watts(data.battery if data else None),
                "house": _watts(data.house if data else None),
            },
        )
