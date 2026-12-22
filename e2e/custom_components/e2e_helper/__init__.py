"""Helper of the end-to-end test: read the status of the chargers now.

Not part of the integration. The test changes the simulated chargers and
would otherwise wait for the next poll (at least 10 seconds). The service
calls the same refresh as the poll timer. Some checks of the test do not
use it, so that polling on its own is still tested.
"""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.typing import ConfigType

DOMAIN = "e2e_helper"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service e2e_helper.refresh."""

    async def refresh(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_entries("goecharger"):
            coordinator = getattr(entry, "runtime_data", None)
            if entry.state is ConfigEntryState.LOADED and coordinator is not None:
                await coordinator.async_refresh()

    hass.services.async_register(DOMAIN, "refresh", refresh)
    return True
