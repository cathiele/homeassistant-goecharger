"""Data update coordinator for a single go-eCharger."""

from collections import deque
from datetime import timedelta
import logging

from aiogoecharger import ApiVersion, GoeCharger, GoeChargerError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .status import UNKNOWN, to_sensor_values

_LOGGER = logging.getLogger(__name__)

MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)


MAX_RECORDED_WRITES = 10


def create_api(hass: HomeAssistant, host: str) -> GoeCharger:
    """Return the client of the charger at host.

    The local HTTP API v1 is used, as before; it uses the HTTP session of
    Home Assistant.
    """
    return GoeCharger(
        host, session=async_get_clientsession(hass), api_version=ApiVersion.V1
    )


async def async_get_sensor_values(api: GoeCharger) -> dict:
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

    def __init__(self, hass: HomeAssistant, host: str) -> None:
        """Initialize the client."""
        self._api = create_api(hass, host)
        self.writes = deque(maxlen=MAX_RECORDED_WRITES)

    def __getattr__(self, name):
        """Return the library attribute, recording calls of setters."""
        attr = getattr(self._api, name)
        if not (name.startswith("async_set") and callable(attr)):
            return attr

        async def recorded_setter(*args):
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


def _format_arg(arg) -> str:
    # Enums (e.g. CableLockMode.LOCKED) are shown with their value.
    if hasattr(arg, "name") and hasattr(arg, "value"):
        return f"{type(arg).__name__}.{arg.name} ({arg.value})"
    return repr(arg)


def update_interval_from_seconds(seconds) -> timedelta:
    """Return the update interval for a configured number of seconds."""
    try:
        interval = timedelta(seconds=int(seconds))
    except (TypeError, ValueError):
        return DEFAULT_UPDATE_INTERVAL
    return max(interval, MIN_UPDATE_INTERVAL)


class GoeChargerCoordinator(DataUpdateCoordinator):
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

    async def _async_update_data(self) -> dict:
        """Fetch the status from the charger."""
        try:
            status = await async_get_sensor_values(self.api)
        except GoeChargerError as err:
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
        return status


type GoeChargerConfigEntry = ConfigEntry[GoeChargerCoordinator]


@callback
def async_get_coordinators(hass: HomeAssistant) -> dict[str, GoeChargerCoordinator]:
    """Return the coordinators of all chargers by name (YAML and UI)."""
    coordinators = dict(hass.data.get(DOMAIN, {}).get("coordinators", {}))
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        coordinators[entry.runtime_data.charger_name] = entry.runtime_data
    return coordinators
