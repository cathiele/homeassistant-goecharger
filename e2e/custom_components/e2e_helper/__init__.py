"""Helpers of the end-to-end test. Not part of the integration.

- e2e_helper.refresh: read the status of the chargers now. The test changes
  the simulated chargers and would otherwise wait for the next poll (at
  least 10 seconds). The service calls the same refresh as the poll timer.
  Some checks of the test do not use it, so that polling on its own is
  still tested.
- e2e_helper.discover: announce a simulated charger as the zeroconf
  integration does when it finds one in the network (mDNS), with the
  properties of a charger with firmware 60.6.
"""

from ipaddress import ip_address

from homeassistant.config_entries import SOURCE_ZEROCONF, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.helpers.typing import ConfigType

DOMAIN = "e2e_helper"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service e2e_helper.refresh."""

    async def refresh(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_entries("goecharger"):
            coordinator = getattr(entry, "runtime_data", None)
            if entry.state is ConfigEntryState.LOADED and coordinator is not None:
                await coordinator.async_refresh()

    async def discover(call: ServiceCall) -> None:
        address = ip_address(call.data["host"])
        serial = str(call.data["serial"])
        discovery_flow.async_create_flow(
            hass,
            "goecharger",
            {"source": SOURCE_ZEROCONF},
            ZeroconfServiceInfo(
                ip_address=address,
                ip_addresses=[address],
                port=int(call.data["port"]),
                hostname=f"go-echarger_{serial}.local.",
                type="_http._tcp.local.",
                name=f"{call.data['name']}._http._tcp.local.",
                properties={
                    "serial": serial,
                    "friendly_name": call.data["name"],
                    "manufacturer": "go-e",
                    "devicefamily": "goecharger",
                    "devicetype": "go-eCharger_V4",
                    "version": "60.6",
                    "protocol": "2",
                    "proto": "4",
                },
            ),
        )

    hass.services.async_register(DOMAIN, "refresh", refresh)
    hass.services.async_register(DOMAIN, "discover", discover)
    return True
