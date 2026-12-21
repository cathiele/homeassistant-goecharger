"""Data update coordinator for a single go-eCharger."""

from datetime import timedelta
import logging

import requests

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from goecharger import GoeCharger

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

MIN_UPDATE_INTERVAL = timedelta(seconds=10)
DEFAULT_UPDATE_INTERVAL = timedelta(seconds=20)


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
        charger_name: str,
        api: GoeCharger,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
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
                f"Error communicating with charger {self.charger_name}: {err}"
            ) from err

        # The library returns an empty status ("unknown") when the charger
        # cannot be reached.
        if status.get("car_status", "unknown") == "unknown":
            raise UpdateFailed(f"Unable to fetch state for charger {self.charger_name}")
        return status
