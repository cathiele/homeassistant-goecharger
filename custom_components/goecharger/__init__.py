"""go-eCharger integration"""

import requests
import voluptuous as vol
import ipaddress
import logging
import homeassistant.helpers.config_validation as cv
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import valid_entity_id
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant import core
from homeassistant.helpers.discovery import async_load_platform

from .const import DOMAIN, CONF_SERIAL, CONF_CHARGERS, CONF_CORRECTION_FACTOR, CONF_NAME, CHARGER_API
from goecharger import GoeCharger

from .coordinator import (
    DEFAULT_UPDATE_INTERVAL,
    MIN_UPDATE_INTERVAL,
    GoeChargerConfigEntry,
    GoeChargerCoordinator,
    RecordingGoeCharger,
    async_get_coordinators,
    update_interval_from_seconds,
)

_LOGGER = logging.getLogger(__name__)

ABSOLUTE_MAX_CURRENT = "charger_absolute_max_current"
SET_CABLE_LOCK_MODE_ATTR = "cable_lock_mode"
SET_ABSOLUTE_MAX_CURRENT_ATTR = "charger_absolute_max_current"
CHARGE_LIMIT = "charge_limit"
SET_MAX_CURRENT_ATTR = "max_current"
CHARGER_NAME_ATTR = "charger_name"

PLATFORMS = ["sensor", "switch", "number", "select"]


def _to_int(value):
    """Convert "16" and "16.0" (state of a number entity) to 16."""
    return int(float(value))

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional(CONF_CHARGERS, default=[]): vol.All([
                    cv.ensure_list, [
                        vol.All({
                            vol.Required(CONF_NAME): vol.All(cv.string),
                            vol.Required(CONF_HOST): vol.All(ipaddress.ip_address, cv.string),
                            vol.Optional(
                                CONF_CORRECTION_FACTOR, default="1.0"
                            ): vol.All(cv.string),
                        })
                    ]
                ]),
                vol.Optional(CONF_HOST): vol.All(ipaddress.ip_address, cv.string),
                vol.Optional(CONF_SERIAL): vol.All(cv.string),
                vol.Optional(
                    CONF_CORRECTION_FACTOR, default="1.0"
                ): vol.All(cv.string),
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_UPDATE_INTERVAL
                ): vol.All(cv.time_period, vol.Clamp(min=MIN_UPDATE_INTERVAL)),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


async def async_setup_entry(hass, config: GoeChargerConfigEntry):
    _LOGGER.debug("async_Setup_entry")
    _LOGGER.debug(repr(config.data))

    name = config.data[CONF_NAME]
    charger = RecordingGoeCharger(config.data[CONF_HOST])
    coordinator = GoeChargerCoordinator(
        hass,
        config,
        name,
        charger,
        update_interval_from_seconds(config.data.get(CONF_SCAN_INTERVAL)),
    )
    # Raises ConfigEntryNotReady if the charger cannot be reached; Home
    # Assistant then retries the setup in the background.
    await coordinator.async_config_entry_first_refresh()

    config.runtime_data = coordinator

    # Entries created before the config flow checked the charger have no
    # unique ID: use the serial number, so the charger cannot be added twice.
    serial = str(coordinator.data.get("serial_number") or "")
    if config.unique_id is None and serial and not any(
        entry.unique_id == serial
        for entry in hass.config_entries.async_entries(DOMAIN)
    ):
        hass.config_entries.async_update_entry(config, unique_id=serial)

    await hass.config_entries.async_forward_entry_setups(config, PLATFORMS)
    return True


async def async_unload_entry(hass, entry: GoeChargerConfigEntry):
    _LOGGER.debug(f"Unloading charger '{entry.data[CONF_NAME]}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_setup(hass: core.HomeAssistant, config: dict) -> bool:
    """Set up go-eCharger platforms and services."""

    _LOGGER.debug("async_setup")
    scan_interval = DEFAULT_UPDATE_INTERVAL

    hass.data[DOMAIN] = {}
    chargerApi = {}
    coordinators = {}
    chargers = []
    if DOMAIN in config:
        scan_interval = config[DOMAIN].get(CONF_SCAN_INTERVAL, DEFAULT_UPDATE_INTERVAL)

        host = config[DOMAIN].get(CONF_HOST, False)
        serial = config[DOMAIN].get(CONF_SERIAL, "unknown")
        try:
            correctionFactor = float(config[DOMAIN].get(CONF_CORRECTION_FACTOR, "1.0"))
        except:
            _LOGGER.warning("can't convert correctionFactor, using 1.0")
            correctionFactor = 1.0

        chargers = config[DOMAIN].get(CONF_CHARGERS, [])

        if host:
            if not serial:
                goeCharger = GoeCharger(host)
                status = await hass.async_add_executor_job(goeCharger.requestStatus)
                serial = status["serial_number"]
            chargers.append([{CONF_NAME: serial, CONF_HOST: host, CONF_CORRECTION_FACTOR: correctionFactor}])
        _LOGGER.debug(repr(chargers))

        for charger in chargers:
            chargerName = charger[0][CONF_NAME]
            host = charger[0][CONF_HOST]
            _LOGGER.debug(f"charger: '{chargerName}' host: '{host}' ")

            goeCharger = RecordingGoeCharger(host)
            chargerApi[chargerName] = goeCharger
            coordinators[chargerName] = GoeChargerCoordinator(
                hass, None, chargerName, goeCharger, scan_interval
            )

    # Chargers from configuration.yaml; chargers set up in the UI keep their
    # coordinator in the config entry (runtime_data).
    hass.data[DOMAIN]["coordinators"] = coordinators

    for coordinator in coordinators.values():
        await coordinator.async_refresh()

    async def async_refresh_chargers(chargerName=None):
        """Refresh the status of one charger or of all chargers."""
        coordinators = async_get_coordinators(hass)
        names = [chargerName] if chargerName else list(coordinators)
        for name in names:
            coordinator = coordinators.get(name)
            if coordinator is not None:
                await coordinator.async_request_refresh()

    def resolve_value(value, attribute, convert):
        """Return a service value given as number, numeric string or entity ID."""
        if not isinstance(value, str):
            return value
        try:
            return convert(value)
        except (ValueError, OverflowError):
            pass
        if not valid_entity_id(value):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_value",
                translation_placeholders={"attribute": attribute, "value": value},
            )
        state = hass.states.get(value)
        if state is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entity_not_found",
                translation_placeholders={"entity_id": value, "attribute": attribute},
            )
        try:
            return convert(state.state)
        except (ValueError, OverflowError) as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_entity_state",
                translation_placeholders={
                    "state": state.state,
                    "entity_id": value,
                    "attribute": attribute,
                },
            ) from err

    async def async_set_on_chargers(chargerNameInput, method, value):
        """Call a setter on one charger or, without a name, on all chargers."""
        chargers = {
            name: coordinator.api
            for name, coordinator in async_get_coordinators(hass).items()
        }
        if chargerNameInput:
            if chargerNameInput not in chargers:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="charger_not_found",
                    translation_placeholders={"charger_name": chargerNameInput},
                )
            targets = {chargerNameInput: chargers[chargerNameInput]}
        else:
            targets = dict(chargers)

        for chargerName, charger in targets.items():
            _LOGGER.debug(f"{method} for charger '{chargerName}' to {value}")
            try:
                await hass.async_add_executor_job(getattr(charger, method), value)
            except (requests.exceptions.RequestException, ValueError) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="update_failed",
                    translation_placeholders={
                        "charger_name": chargerName,
                        "error": str(err),
                    },
                ) from err

        await async_refresh_chargers(chargerNameInput)

    async def async_handle_set_max_current(call):
        """Handle the service call to set the max current."""
        maxCurrent = resolve_value(
            call.data.get(SET_MAX_CURRENT_ATTR, 32),  # TODO: dynamic based on chargers absolute_max-setting
            SET_MAX_CURRENT_ATTR,
            _to_int,
        )
        maxCurrent = min(max(maxCurrent, 6), 32)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "setTmpMaxCurrent", maxCurrent
        )

    async def async_handle_set_absolute_max_current(call):
        """Handle the service call to set the absolute max current."""
        absoluteMaxCurrent = resolve_value(
            call.data.get(SET_ABSOLUTE_MAX_CURRENT_ATTR, 16),
            SET_ABSOLUTE_MAX_CURRENT_ATTR,
            _to_int,
        )
        absoluteMaxCurrent = min(max(absoluteMaxCurrent, 6), 32)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "setAbsoluteMaxCurrent", absoluteMaxCurrent
        )

    async def async_handle_set_cable_lock_mode(call):
        """Handle the service call to set the cable lock mode."""
        cableLockMode = resolve_value(
            call.data.get(SET_CABLE_LOCK_MODE_ATTR, 0), SET_CABLE_LOCK_MODE_ATTR, _to_int
        )
        cableLockModeEnum = GoeCharger.CableLockMode.UNLOCKCARFIRST
        if cableLockMode == 1:
            cableLockModeEnum = GoeCharger.CableLockMode.AUTOMATIC
        if cableLockMode >= 2:
            cableLockModeEnum = GoeCharger.CableLockMode.LOCKED
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "setCableLockMode", cableLockModeEnum
        )

    async def async_handle_set_charge_limit(call):
        """Handle the service call to set charge limit."""
        chargeLimit = resolve_value(call.data.get(CHARGE_LIMIT, 0.0), CHARGE_LIMIT, float)
        chargeLimit = max(chargeLimit, 0)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "setChargeLimit", chargeLimit
        )

    hass.services.async_register(DOMAIN, "set_max_current", async_handle_set_max_current)
    hass.services.async_register(
        DOMAIN, "set_absolute_max_current", async_handle_set_absolute_max_current
    )
    hass.services.async_register(DOMAIN, "set_cable_lock_mode", async_handle_set_cable_lock_mode)
    hass.services.async_register(DOMAIN, "set_charge_limit", async_handle_set_charge_limit)

    hass.async_create_task(async_load_platform(
        hass, "sensor", DOMAIN, {CONF_CHARGERS: chargers, CHARGER_API: chargerApi}, config)
    )
    hass.async_create_task(async_load_platform(
        hass, "switch", DOMAIN, {CONF_CHARGERS: chargers, CHARGER_API: chargerApi}, config)
    )
    for platform in ("number", "select"):
        hass.async_create_task(
            async_load_platform(hass, platform, DOMAIN, {CONF_CHARGERS: chargers}, config)
        )

    return True
