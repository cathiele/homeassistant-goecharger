"""Base entity for go-eCharger."""

import requests

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GoeChargerCoordinator


class GoeChargerEntity(CoordinatorEntity):
    """Entity of one charger, updated by its coordinator.

    The name of the entity is translated (translation_key) and shown after
    the name of the charger (device). The entity IDs are set by the
    platforms and stay as they were.
    """

    _attr_has_entity_name = True

    def __init__(self, coordinator: GoeChargerCoordinator, chargerName: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._chargername = chargerName
        data = coordinator.data or {}
        self._attr_device_info = {
            # Kept as before: the device is identified by the charger name.
            "identifiers": {(DOMAIN, chargerName)},
            "name": chargerName,
            "manufacturer": "go-e",
            "model": "HOME",
            "sw_version": data.get("firmware"),
            "serial_number": data.get("serial_number"),
            "configuration_url": f"http://{coordinator.api.host}",
        }

    @property
    def available(self) -> bool:
        """Return True if the charger's status is known."""
        return super().available and self.coordinator.data is not None

    async def async_write_setting(self, method: str, value) -> None:
        """Write a setting with a library setter and refresh the status."""
        try:
            await self.hass.async_add_executor_job(
                getattr(self.coordinator.api, method), value
            )
        except (requests.exceptions.RequestException, ValueError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={
                    "charger_name": self._chargername,
                    "error": str(err),
                },
            ) from err
        # Read the status right away (not debounced): a second setting
        # changed within 10 seconds is shown at once, not 10 seconds later.
        await self.coordinator.async_refresh()
