"""Base entity for go-eCharger."""

from collections.abc import Iterable
from typing import Any

from aiogoecharger import GoeChargerError

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GoeChargerCoordinator
from .v2 import model_name


@callback
def async_remove_unsupported(
    hass: HomeAssistant, platform: str, charger_name: str, keys: Iterable[str]
) -> None:
    """Remove entities the API of the charger does not support.

    E.g. after a change from API v2 to API v1 in the settings.
    """
    registry = er.async_get(hass)
    for key in keys:
        unique_id = f"{charger_name}_{key}"
        if entity_id := registry.async_get_entity_id(platform, DOMAIN, unique_id):
            registry.async_remove(entity_id)


class GoeChargerEntity(CoordinatorEntity[GoeChargerCoordinator]):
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
        # A TypedDict before Home Assistant 2026.12, a dataclass since
        self._attr_device_info = DeviceInfo(
            # Kept as before: the device is identified by the charger name.
            identifiers={(DOMAIN, chargerName)},
            name=chargerName,
            manufacturer="go-e",
            # Model and variant reported by the API v2
            model=model_name(coordinator.charger_status),
            sw_version=data.get("firmware"),
            serial_number=data.get("serial_number"),
            configuration_url=f"http://{coordinator.api.host}",
        )

    @property
    def available(self) -> bool:
        """Return True if the charger's status is known."""
        return super().available and self.coordinator.data is not None

    async def async_write_setting(self, method: str, *args: Any) -> None:
        """Write a setting with a library setter and refresh the status."""
        try:
            await getattr(self.coordinator.api, method)(*args)
        except (GoeChargerError, ValueError) as err:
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
