import logging
from datetime import timedelta

from aiogoecharger import GoeChargerError
import voluptuous as vol

from homeassistant import config_entries

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .coordinator import api_version_of, async_get_sensor_values, create_api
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
)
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

SETTINGS_SCHEMA = {
    vol.Optional(CONF_SCAN_INTERVAL, default=20): int,
    vol.Required(CONF_CORRECTION_FACTOR, default="1.0"): str,
    vol.Required(
        CONF_MAX_CURRENT_LIMIT, default=str(DEFAULT_MAX_CURRENT_LIMIT)
    ): MAX_CURRENT_LIMIT_SELECTOR,
    vol.Required(CONF_API_VERSION, default=DEFAULT_API_VERSION): API_VERSION_SELECTOR,
}


def _with_int_limit(info):
    """Store the max current limit as number (the selector returns text)."""
    return {**info, CONF_MAX_CURRENT_LIMIT: int(info[CONF_MAX_CURRENT_LIMIT])}


class CannotConnect(Exception):
    """The charger could not be reached."""


class ApiNotSupported(Exception):
    """The charger answers, but not with the chosen API."""


async def _async_request_serial_number(hass, host, api_setting=API_V1):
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

    async def async_step_user(self, info):
        errors = {}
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
                vol.Schema(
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

    async def async_step_import(self, import_data):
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

    async def async_step_reconfigure(self, info=None):
        """Change the address and settings of a charger.

        The name cannot be changed: it is part of the entity IDs.
        """
        entry = self._get_reconfigure_entry()
        errors = {}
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
            **entry.data,
            CONF_MAX_CURRENT_LIMIT: str(
                entry.data.get(CONF_MAX_CURRENT_LIMIT, DEFAULT_MAX_CURRENT_LIMIT)
            ),
            CONF_API_VERSION: entry.data.get(
                CONF_API_VERSION, EXISTING_ENTRY_API_VERSION
            ),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): str, **SETTINGS_SCHEMA}),
                info or current,
            ),
            errors=errors,
            description_placeholders={"docs_url": DOCS_URL},
        )
