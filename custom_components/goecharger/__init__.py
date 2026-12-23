"""go-eCharger integration"""

import asyncio
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from aiogoecharger import ApiVersion, CableLockMode, GoeChargerError
import voluptuous as vol
import ipaddress
import logging
import homeassistant.helpers.config_validation as cv
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL
from homeassistant.core import valid_entity_id
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant import core
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import slugify

from .const import DOMAIN, CONF_SERIAL, CONF_CHARGERS, CONF_CORRECTION_FACTOR, CONF_NAME, CHARGER_API, CONF_API_VERSION, API_V1, API_V2, CONF_PV_DATA
from .pv_data import PvDataSender

from .coordinator import (
    DEFAULT_UPDATE_INTERVAL,
    MIN_UPDATE_INTERVAL,
    GoeChargerConfigEntry,
    GoeChargerCoordinator,
    RecordingGoeCharger,
    api_version_of,
    async_get_coordinators,
    async_get_sensor_values,
    create_api,
    entry_setting,
    update_interval_from_seconds,
)

_LOGGER = logging.getLogger(__name__)

ABSOLUTE_MAX_CURRENT = "charger_absolute_max_current"
SET_CABLE_LOCK_MODE_ATTR = "cable_lock_mode"
SET_ABSOLUTE_MAX_CURRENT_ATTR = "charger_absolute_max_current"
CHARGE_LIMIT = "charge_limit"
SET_MAX_CURRENT_ATTR = "max_current"
CHARGER_NAME_ATTR = "charger_name"

PLATFORMS = ["sensor", "switch", "number", "select", "button", "time"]


def _to_int(value: Any) -> int:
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


async def async_setup_entry(hass: core.HomeAssistant, config: GoeChargerConfigEntry) -> bool:
    _LOGGER.debug("async_Setup_entry")
    _LOGGER.debug(repr(config.data))

    name = config.data[CONF_NAME]
    # Each charger has its own client: one can use the API v1, another v2.
    charger = RecordingGoeCharger(
        hass, config.data[CONF_HOST], api_version_of(config.data.get(CONF_API_VERSION))
    )
    coordinator = GoeChargerCoordinator(
        hass,
        config,
        name,
        charger,
        update_interval_from_seconds(entry_setting(config, CONF_SCAN_INTERVAL)),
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

    if entry_setting(config, CONF_PV_DATA, False) and charger.api_version is ApiVersion.V2:
        coordinator.pv_data_sender = PvDataSender(
            hass, name, charger, {**config.data, **config.options}
        )
        config.async_on_unload(coordinator.pv_data_sender.async_start())

    await hass.config_entries.async_forward_entry_setups(config, PLATFORMS)

    if CONF_API_VERSION not in config.data:
        # Set up before the API setting existed: API v1. Tell the user if the
        # charger also has the API v2.
        config.async_create_background_task(
            hass, _async_check_api_v2(hass, config), "goecharger check API v2"
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, api_v2_issue_id(config.entry_id))
    return True


def api_v2_issue_id(entry_id: str) -> str:
    """Return the ID of the issue "the charger also has the API v2"."""
    return f"api_v2_available_{entry_id}"


async def _async_check_api_v2(hass: core.HomeAssistant, config: GoeChargerConfigEntry) -> None:
    try:
        await async_get_sensor_values(
            create_api(hass, config.data[CONF_HOST], api_version_of(API_V2))
        )
    except (GoeChargerError, ValueError):
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        api_v2_issue_id(config.entry_id),
        is_fixable=True,
        severity=ir.IssueSeverity.WARNING,
        translation_key="api_v2_available",
        translation_placeholders={"charger_name": config.data[CONF_NAME]},
        data={"entry_id": config.entry_id},
    )


async def async_unload_entry(hass: core.HomeAssistant, entry: GoeChargerConfigEntry) -> bool:
    _LOGGER.debug(f"Unloading charger '{entry.data[CONF_NAME]}")
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_set_up_yaml_chargers(
    hass: core.HomeAssistant,
    config: ConfigType,
    chargers: list[Any],
    scan_interval: timedelta,
) -> None:
    """Import the chargers from configuration.yaml into config entries.

    The entities keep their IDs: config entries use the same unique IDs. A
    charger that cannot be imported (e.g. offline at startup) is set up
    from configuration.yaml as before, and the import is tried again at
    the next start. A charger with a config entry of the same name was
    imported before and is not set up from configuration.yaml anymore.

    Runs as a task after the setup of the integration: the import creates a
    config entry, which can only be set up once the integration is set up.
    """
    imported = {
        entry.data.get(CONF_NAME) for entry in hass.config_entries.async_entries(DOMAIN)
    }

    async def async_import(charger: list[dict[str, Any]]) -> str | None:
        data = charger[0]
        if data[CONF_NAME] in imported:
            return None
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_IMPORT},
            data={
                CONF_NAME: data[CONF_NAME],
                CONF_HOST: data[CONF_HOST],
                CONF_SCAN_INTERVAL: int(scan_interval.total_seconds()),
                CONF_CORRECTION_FACTOR: str(data.get(CONF_CORRECTION_FACTOR, "1.0")),
            },
        )
        if result["type"] is FlowResultType.CREATE_ENTRY:
            return None
        return result.get("reason", "cannot_connect")

    reasons = await asyncio.gather(*(async_import(charger) for charger in chargers))

    not_imported: list[Any] = []
    for charger, reason in zip(chargers, reasons):
        name = charger[0][CONF_NAME]
        issue_id = f"yaml_import_failed_{slugify(name)}"
        if reason is None:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue
        _LOGGER.warning(
            "Charger '%s' could not be imported from configuration.yaml (%s); "
            "it is set up from configuration.yaml",
            name,
            reason,
        )
        not_imported.append(charger)
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=(
                "yaml_import_already_configured"
                if reason == "already_configured"
                else "yaml_import_cannot_connect"
            ),
            translation_placeholders={
                "charger_name": name,
                "host": charger[0][CONF_HOST],
            },
        )

    if not_imported:
        ir.async_delete_issue(hass, DOMAIN, "deprecated_yaml")
    else:
        ir.async_create_issue(
            hass,
            DOMAIN,
            "deprecated_yaml",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="deprecated_yaml",
        )
        return

    # Set up the chargers that were not imported from configuration.yaml,
    # as before.
    coordinators = hass.data[DOMAIN]["coordinators"]
    chargerApi: dict[str, RecordingGoeCharger] = {}
    for charger in not_imported:
        chargerName = charger[0][CONF_NAME]
        host = charger[0][CONF_HOST]
        _LOGGER.debug(f"charger: '{chargerName}' host: '{host}' ")

        # configuration.yaml: API v1, as before
        goeCharger = RecordingGoeCharger(hass, host, api_version_of(API_V1))
        chargerApi[chargerName] = goeCharger
        coordinators[chargerName] = GoeChargerCoordinator(
            hass, None, chargerName, goeCharger, scan_interval
        )
        await coordinators[chargerName].async_refresh()

    for platform in PLATFORMS:
        await async_load_platform(
            hass,
            platform,
            DOMAIN,
            {CONF_CHARGERS: not_imported, CHARGER_API: chargerApi},
            config,
        )


async def async_setup(hass: core.HomeAssistant, config: ConfigType) -> bool:
    """Set up go-eCharger platforms and services."""

    _LOGGER.debug("async_setup")
    scan_interval = DEFAULT_UPDATE_INTERVAL

    hass.data[DOMAIN] = {}
    chargers: list[Any] = []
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
                status = await async_get_sensor_values(
                    create_api(hass, host, api_version_of(API_V1))
                )
                serial = status["serial_number"]
            chargers.append([{CONF_NAME: serial, CONF_HOST: host, CONF_CORRECTION_FACTOR: correctionFactor}])
        _LOGGER.debug(repr(chargers))


    # Chargers from configuration.yaml that could not be imported; chargers
    # set up in the UI keep their coordinator in the config entry
    # (runtime_data).
    hass.data[DOMAIN]["coordinators"] = {}

    async def async_refresh_chargers(chargerName: str | None = None) -> None:
        """Refresh the status of one charger or of all chargers."""
        coordinators = async_get_coordinators(hass)
        names = [chargerName] if chargerName else list(coordinators)
        for name in names:
            coordinator = coordinators.get(name)
            if coordinator is not None:
                # Not debounced: the new setting is shown at once.
                await coordinator.async_refresh()

    def resolve_value(value: Any, attribute: str, convert: Callable[[str], Any]) -> Any:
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

    async def async_set_on_chargers(chargerNameInput: str, method: str, value: Any) -> None:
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
                await getattr(charger, method)(value)
            except (GoeChargerError, ValueError) as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="update_failed",
                    translation_placeholders={
                        "charger_name": chargerName,
                        "error": str(err),
                    },
                ) from err

        await async_refresh_chargers(chargerNameInput)

    async def async_handle_set_max_current(call: core.ServiceCall) -> None:
        """Handle the service call to set the max current."""
        maxCurrent = resolve_value(
            call.data.get(SET_MAX_CURRENT_ATTR, 32),  # TODO: dynamic based on chargers absolute_max-setting
            SET_MAX_CURRENT_ATTR,
            _to_int,
        )
        maxCurrent = min(max(maxCurrent, 6), 32)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "async_set_current", maxCurrent
        )

    async def async_handle_set_absolute_max_current(call: core.ServiceCall) -> None:
        """Handle the service call to set the absolute max current."""
        absoluteMaxCurrent = resolve_value(
            call.data.get(SET_ABSOLUTE_MAX_CURRENT_ATTR, 16),
            SET_ABSOLUTE_MAX_CURRENT_ATTR,
            _to_int,
        )
        absoluteMaxCurrent = min(max(absoluteMaxCurrent, 6), 32)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "async_set_absolute_max_current", absoluteMaxCurrent
        )

    async def async_handle_set_cable_lock_mode(call: core.ServiceCall) -> None:
        """Handle the service call to set the cable lock mode."""
        cableLockMode = resolve_value(
            call.data.get(SET_CABLE_LOCK_MODE_ATTR, 0), SET_CABLE_LOCK_MODE_ATTR, _to_int
        )
        cableLockModeEnum = CableLockMode.UNLOCK_CAR_FIRST
        if cableLockMode == 1:
            cableLockModeEnum = CableLockMode.AUTOMATIC
        if cableLockMode >= 2:
            cableLockModeEnum = CableLockMode.LOCKED
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "async_set_cable_lock_mode", cableLockModeEnum
        )

    async def async_handle_set_charge_limit(call: core.ServiceCall) -> None:
        """Handle the service call to set charge limit."""
        chargeLimit = resolve_value(call.data.get(CHARGE_LIMIT, 0.0), CHARGE_LIMIT, float)
        chargeLimit = max(chargeLimit, 0)
        await async_set_on_chargers(
            call.data.get(CHARGER_NAME_ATTR, ''), "async_set_charge_limit", chargeLimit
        )

    hass.services.async_register(DOMAIN, "set_max_current", async_handle_set_max_current)
    hass.services.async_register(
        DOMAIN, "set_absolute_max_current", async_handle_set_absolute_max_current
    )
    hass.services.async_register(DOMAIN, "set_cable_lock_mode", async_handle_set_cable_lock_mode)
    hass.services.async_register(DOMAIN, "set_charge_limit", async_handle_set_charge_limit)

    if chargers:
        hass.async_create_task(
            _async_set_up_yaml_chargers(hass, config, chargers, scan_interval),
            eager_start=False,
        )

    return True
