import logging
from datetime import timedelta

import requests
import voluptuous as vol

from homeassistant import config_entries

from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from goecharger import GoeCharger

from .const import DOMAIN, CONF_NAME, CONF_CORRECTION_FACTOR
_LOGGER = logging.getLogger(__name__)


DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)
MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DOCS_URL = "https://github.com/cathiele/homeassistant-goecharger"


class CannotConnect(Exception):
    """The charger could not be reached."""


def _request_serial_number(host):
    """Return the serial number of the charger at host."""
    try:
        status = GoeCharger(host).requestStatus()
    except (requests.exceptions.RequestException, ValueError) as err:
        raise CannotConnect from err
    if status.get("car_status", "unknown") == "unknown":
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
                    serial = await self.hass.async_add_executor_job(
                        _request_serial_number, info[CONF_HOST]
                    )
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    if serial:
                        await self.async_set_unique_id(serial)
                        self._abort_if_unique_id_configured()
                    return self.async_create_entry(title=info[CONF_NAME], data=info)

        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_NAME): str,
                        vol.Optional(
                            CONF_SCAN_INTERVAL, default=20
                        ): int,
                        vol.Required(
                            CONF_CORRECTION_FACTOR, default="1.0"
                        ): str,
                    }
                ),
                info,
            ),
            errors=errors,
            description_placeholders={"docs_url": DOCS_URL},
        )
