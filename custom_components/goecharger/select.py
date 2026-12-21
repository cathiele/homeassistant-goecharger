"""Select entities to change the settings of a go-eCharger."""

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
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

# Option of the select -> value of the charger (stp): stop charging manually
# or when the charge limit is reached.
STOP_MODES = {
    "manual": False,
    "kwh_based": True,
}


@dataclass(frozen=True, kw_only=True)
class GoeChargerSelectDescription(SelectEntityDescription):
    """Setting of the charger that is changed with a select."""

    value_key: str
    setter: str
    # Option -> value written with the setter
    values: dict[str, Any]
    # Option -> value in the charger's status
    states: dict[str, Any]


SELECTS = (
    GoeChargerSelectDescription(
        key="cable_lock_mode",
        name="Cable lock mode",
        translation_key="cable_lock_mode",
        value_key="cable_lock_mode",
        setter="setCableLockMode",
        values=CABLE_LOCK_MODES,
        states={option: mode.value for option, mode in CABLE_LOCK_MODES.items()},
        options=list(CABLE_LOCK_MODES),
        entity_category=EntityCategory.CONFIG,
    ),
    GoeChargerSelectDescription(
        key="stop_mode",
        name="Stop mode",
        translation_key="stop_mode",
        value_key="stop_mode",
        setter="setAutoStop",
        values=STOP_MODES,
        # Texts of the stop mode sensor
        states={
            "manual": GoeCharger.GO_STOP_MODE["0"],
            "kwh_based": GoeCharger.GO_STOP_MODE["2"],
        },
        options=list(STOP_MODES),
    ),
)


def _create_selects(coordinator: GoeChargerCoordinator, chargerName: str):
    return [
        GoeChargerSelect(coordinator, chargerName, description)
        for description in SELECTS
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the selects of a charger set up in the UI."""
    async_add_entities(
        _create_selects(config_entry.runtime_data, config_entry.data[CONF_NAME])
    )


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up the selects of chargers from configuration.yaml."""
    if discovery_info is None:
        return
    entities = []
    for charger in discovery_info[CONF_CHARGERS]:
        chargerName = charger[0][CONF_NAME]
        entities.extend(
            _create_selects(hass.data[DOMAIN]["coordinators"][chargerName], chargerName)
        )
    async_add_entities(entities)


class GoeChargerSelect(GoeChargerEntity, SelectEntity):
    """Setting of a charger as select."""

    entity_description: GoeChargerSelectDescription

    def __init__(
        self,
        coordinator: GoeChargerCoordinator,
        chargerName: str,
        description: GoeChargerSelectDescription,
    ) -> None:
        """Initialize the select."""
        super().__init__(coordinator, chargerName)
        self.entity_description = description
        self.entity_id = f"select.goecharger_{slugify(chargerName)}_{description.key}"
        self._attr_unique_id = f"{chargerName}_{description.key}"

    @property
    def current_option(self) -> str | None:
        """Return the current setting."""
        value = self.coordinator.data.get(self.entity_description.value_key)
        for option, state in self.entity_description.states.items():
            if state == value:
                return option
        return None

    async def async_select_option(self, option: str) -> None:
        """Write the setting to the charger."""
        await self.async_write_setting(
            self.entity_description.setter, self.entity_description.values[option]
        )
