"""Data update coordinator for a single go-eCharger."""

from collections import deque
from datetime import timedelta
import logging
from typing import Any

from aiogoecharger import ApiVersion, ChargerStatus, GoeCharger, GoeChargerError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    API_AUTO,
    API_V1,
    API_V2,
    CONF_API_VERSION,
    DOMAIN,
    EXISTING_ENTRY_API_VERSION,
)
from .pv_data import PvDataSender
from .status import UNKNOWN, to_sensor_values
from .v2 import v2_values

_LOGGER = logging.getLogger(__name__)

MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)


MAX_RECORDED_WRITES = 10
# Sent every 5 seconds: not recorded, the PV data has its own diagnostics.
UNRECORDED_SETTERS = frozenset({"async_set_pv_data"})


def api_version_of(setting: str | None) -> ApiVersion | None:
    """Return the API version for the setting; None = detect."""
    return {API_V1: ApiVersion.V1, API_V2: ApiVersion.V2}.get(
        setting or EXISTING_ENTRY_API_VERSION
    )


OTHER_API = {API_V1: API_V2, API_V2: API_V1}


def api_issue_id(entry_id: str) -> str:
    """Return the ID of the issue "the chosen API does not answer"."""
    return f"api_not_available_{entry_id}"


def create_api(
    hass: HomeAssistant, host: str, api_version: ApiVersion | None = None
) -> GoeCharger:
    """Return the client of the charger at host.

    api_version None: the API version is detected (API v2 if the charger has it).
    It uses the HTTP session of Home Assistant.
    """
    return GoeCharger(
        host, session=async_get_clientsession(hass), api_version=api_version
    )


async def async_get_sensor_values(api: GoeCharger) -> dict[str, Any]:
    """Return the values of the sensors.

    Raises GoeChargerError if the charger cannot be reached or does not
    answer with a status.
    """
    return to_sensor_values(await api.async_get_status())


class RecordingGoeCharger:
    """Library client that remembers the last settings written to the charger.

    Every setter of the library (async_set_current, async_set_allow_charging,
    ...) is passed through unchanged; time, call and result are kept for
    the diagnostics.
    """

    def __init__(
        self, hass: HomeAssistant, host: str, api_version: ApiVersion | None = None
    ) -> None:
        """Initialize the client."""
        self._api = create_api(hass, host, api_version)
        self.writes: deque[dict[str, str]] = deque(maxlen=MAX_RECORDED_WRITES)

    def __getattr__(self, name: str) -> Any:
        """Return the library attribute, recording calls of setters."""
        attr = getattr(self._api, name)
        if not (name.startswith("async_set") and callable(attr)) or name in UNRECORDED_SETTERS:
            return attr

        async def recorded_setter(*args: Any) -> Any:
            write = {
                "time": dt_util.utcnow().isoformat(),
                "call": f"{name}({', '.join(_format_arg(arg) for arg in args)})",
            }
            try:
                result = await attr(*args)
            except Exception as err:
                write["result"] = f"{type(err).__name__}: {err}"
                self.writes.append(write)
                raise
            write["result"] = "ok"
            self.writes.append(write)
            return result

        return recorded_setter


def _format_arg(arg: Any) -> str:
    # Enums (e.g. CableLockMode.LOCKED) are shown with their value.
    if hasattr(arg, "name") and hasattr(arg, "value"):
        return f"{type(arg).__name__}.{arg.name} ({arg.value})"
    return repr(arg)


def entry_setting(entry: ConfigEntry, key: str, default: Any = None) -> Any:
    """Return a setting of a charger: from the options, else from the setup."""
    if key in entry.options:
        return entry.options[key]
    return entry.data.get(key, default)


def update_interval_from_seconds(seconds: Any) -> timedelta:
    """Return the update interval for a configured number of seconds."""
    try:
        interval = timedelta(seconds=int(seconds))
    except (TypeError, ValueError):
        return DEFAULT_UPDATE_INTERVAL
    return max(interval, MIN_UPDATE_INTERVAL)


class GoeChargerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch the status of one charger."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry | None,
        charger_name: str,
        api: RecordingGoeCharger,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            # None for chargers from configuration.yaml.
            config_entry=config_entry,
            name=f"{DOMAIN} {charger_name}",
            update_interval=update_interval,
        )
        self.charger_name = charger_name
        self.api = api
        # The other API was already tried since the last successful update
        self._other_api_checked = False
        # Last status of the library, e.g. for values of the API v2
        self.charger_status: ChargerStatus | None = None
        # Sends PV data from Home Assistant sensors (option, API v2)
        self.pv_data_sender: PvDataSender | None = None

    @property
    def variant(self) -> int | None:
        """Variant in kW (11 or 22) if the charger reports it (API v2)."""
        return self.charger_status.variant if self.charger_status else None

    async def _async_check_other_api(self) -> None:
        """Tell the user if the charger only answers with the other API.

        E.g. the API v1 is chosen, but only the API v2 is enabled in the
        go-e app. Tried once per series of failed updates.
        """
        entry = self.config_entry
        if entry is None or self._other_api_checked:
            return
        self._other_api_checked = True
        setting = entry.data.get(CONF_API_VERSION, EXISTING_ENTRY_API_VERSION)
        others = [OTHER_API[setting]] if setting in OTHER_API else [API_V1, API_V2]
        for other in others:
            try:
                await async_get_sensor_values(
                    create_api(self.hass, entry.data["host"], api_version_of(other))
                )
            except (GoeChargerError, ValueError):
                continue
            if setting == API_AUTO:
                # Automatic: detect the API again
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                api_issue_id(entry.entry_id),
                is_fixable=True,
                severity=ir.IssueSeverity.ERROR,
                translation_key="api_not_available",
                translation_placeholders={
                    "charger_name": self.charger_name,
                    "api": setting,
                    "other_api": other,
                },
                data={"entry_id": entry.entry_id, "api_version": other},
            )
            return

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the status from the charger."""
        try:
            charger_status = await self.api.async_get_status()
            status = to_sensor_values(charger_status)
        except GoeChargerError as err:
            await self._async_check_other_api()
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "charger_name": self.charger_name,
                    "error": str(err),
                },
            ) from err

        # An answer without the state of the car is not the status of a charger.
        if status["car_status"] == UNKNOWN:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_status",
                translation_placeholders={"charger_name": self.charger_name},
            )
        self.charger_status = charger_status
        if self.api.api_version is ApiVersion.V2:
            status.update(v2_values(charger_status))
        if self.config_entry is not None:
            # The API answers (again)
            ir.async_delete_issue(
                self.hass, DOMAIN, api_issue_id(self.config_entry.entry_id)
            )
        self._other_api_checked = False
        return status


type GoeChargerConfigEntry = ConfigEntry[GoeChargerCoordinator]


@callback
def async_get_coordinators(hass: HomeAssistant) -> dict[str, GoeChargerCoordinator]:
    """Return the coordinators of all chargers by name (YAML and UI)."""
    coordinators = dict(hass.data.get(DOMAIN, {}).get("coordinators", {}))
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        coordinators[entry.runtime_data.charger_name] = entry.runtime_data
    return coordinators
