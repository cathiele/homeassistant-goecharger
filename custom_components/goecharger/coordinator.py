"""Data update coordinator for a single go-eCharger."""

from collections import deque
from datetime import timedelta
import logging

import requests

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from goecharger import GoeCharger

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)


MAX_RECORDED_WRITES = 10


class RecordingGoeCharger:
    """Library client that remembers the last settings written to the charger.

    Every public setter of the library (setTmpMaxCurrent, setAllowCharging,
    ...) is passed through unchanged; time, call and result are kept for
    the diagnostics.
    """

    def __init__(self, host: str) -> None:
        """Initialize the client."""
        self._api = GoeCharger(host)
        self.writes = deque(maxlen=MAX_RECORDED_WRITES)

    def __getattr__(self, name):
        """Return the library attribute, recording calls of setters."""
        attr = getattr(self._api, name)
        if not (name.startswith("set") and callable(attr)):
            return attr

        def recorded_setter(*args):
            write = {
                "time": dt_util.utcnow().isoformat(),
                "call": f"{name}({', '.join(_format_arg(arg) for arg in args)})",
            }
            try:
                result = attr(*args)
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
            status = await self.hass.async_add_executor_job(self.api.requestStatus)
        except (requests.exceptions.RequestException, ValueError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "charger_name": self.charger_name,
                    "error": str(err),
                },
            ) from err

        # The library returns an empty status ("unknown") when the charger
        # cannot be reached.
        if status.get("car_status", "unknown") == "unknown":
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
