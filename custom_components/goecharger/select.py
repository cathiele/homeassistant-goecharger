"""Select entities to change the settings of a go-eCharger."""

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import slugify

from goecharger import GoeCharger

from .const import CONF_CHARGERS, CONF_NAME, DOMAIN
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator
from .entity import GoeChargerEntity

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1

# Option of the select -> value of the charger (ust)
CABLE_LOCK_MODES = {
    "unlock_car_first": GoeCharger.CableLockMode.UNLOCKCARFIRST,
    "automatic": GoeCharger.CableLockMode.AUTOMATIC,
    "locked": GoeCharger.CableLockMode.LOCKED,
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the selects of a charger set up in the UI."""
    async_add_entities(
        [
            GoeChargerCableLockModeSelect(
                config_entry.runtime_data, config_entry.data[CONF_NAME]
            )
        ]
    )


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the selects of chargers from configuration.yaml."""
    if discovery_info is None:
        return
    async_add_entities(
        [
            GoeChargerCableLockModeSelect(
                hass.data[DOMAIN]["coordinators"][charger[0][CONF_NAME]],
                charger[0][CONF_NAME],
            )
            for charger in discovery_info[CONF_CHARGERS]
        ]
    )


class GoeChargerCableLockModeSelect(GoeChargerEntity, SelectEntity):
    """Cable lock mode of a charger."""

    _attr_name = "Cable lock mode"
    _attr_translation_key = "cable_lock_mode"
    _attr_options = list(CABLE_LOCK_MODES)
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: GoeChargerCoordinator, chargerName: str) -> None:
        """Initialize the select."""
        super().__init__(coordinator, chargerName)
        self.entity_id = f"select.goecharger_{slugify(chargerName)}_cable_lock_mode"
        self._attr_unique_id = f"{chargerName}_cable_lock_mode"

    @property
    def current_option(self) -> str | None:
        """Return the current cable lock mode."""
        value = self.coordinator.data.get("cable_lock_mode")
        for option, mode in CABLE_LOCK_MODES.items():
            if mode.value == value:
                return option
        return None

    async def async_select_option(self, option: str) -> None:
        """Write the cable lock mode to the charger."""
        await self.async_write_setting("setCableLockMode", CABLE_LOCK_MODES[option])
