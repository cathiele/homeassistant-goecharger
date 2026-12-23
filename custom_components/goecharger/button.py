"""Buttons of a go-eCharger (only with the API v2)."""

from aiogoecharger import ApiVersion
from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util import slugify

from .const import CONF_NAME
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator
from .entity import GoeChargerEntity, async_remove_unsupported

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the buttons of a charger set up in the UI."""
    coordinator = config_entry.runtime_data
    name = config_entry.data[CONF_NAME]
    if coordinator.api.api_version is not ApiVersion.V2:
        # The API v1 cannot restart the charger
        async_remove_unsupported(hass, "button", name, ["restart"])
        return
    async_add_entities([GoeChargerRestartButton(coordinator, name)])


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Chargers from configuration.yaml use the API v1: no buttons."""


class GoeChargerRestartButton(GoeChargerEntity, ButtonEntity):
    """Restart the charger."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GoeChargerCoordinator, chargerName: str) -> None:
        """Initialize the button."""
        super().__init__(coordinator, chargerName)
        self.entity_id = f"button.goecharger_{slugify(chargerName)}_restart"
        self._attr_unique_id = f"{chargerName}_restart"

    async def async_press(self) -> None:
        """Restart the charger."""
        await self.async_write_setting("async_reboot")
