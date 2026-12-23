"""Select entities to change the settings of a go-eCharger."""

from dataclasses import dataclass
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util import slugify

from aiogoecharger import ApiVersion, CableLockMode, StopMode

from .const import CONF_CHARGERS, CONF_NAME, DOMAIN
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator
from .entity import GoeChargerEntity, async_remove_unsupported
from .status import CABLE_LOCK_MODE, STOP_MODE
from .v2 import CHARGING_MODES, FORCE_STATES, PHASE_MODES

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1

# Option of the select -> value of the charger (ust)
CABLE_LOCK_MODES = {
    "unlock_car_first": CableLockMode.UNLOCK_CAR_FIRST,
    "automatic": CableLockMode.AUTOMATIC,
    "locked": CableLockMode.LOCKED,
}

# Option of the select -> value of the charger (stp): stop charging manually
# or when the charge limit is reached.
STOP_MODES = {
    "manual": StopMode.MANUAL,
    "kwh_based": StopMode.KWH,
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
    # Only with the API v1 (the API v2 has no stop mode)
    v1_only: bool = False
    # Only with the API v2, if the charger reports the value
    v2_only: bool = False


SELECTS = (
    GoeChargerSelectDescription(
        key="cable_lock_mode",
        translation_key="cable_lock_mode",
        value_key="cable_lock_mode",
        setter="async_set_cable_lock_mode",
        values=CABLE_LOCK_MODES,
        states={option: CABLE_LOCK_MODE[mode] for option, mode in CABLE_LOCK_MODES.items()},
        options=list(CABLE_LOCK_MODES),
        entity_category=EntityCategory.CONFIG,
    ),
    GoeChargerSelectDescription(
        key="stop_mode",
        translation_key="stop_mode",
        value_key="stop_mode",
        setter="async_set_stop_mode",
        values=STOP_MODES,
        # Texts of the stop mode sensor
        states={option: STOP_MODE[mode] for option, mode in STOP_MODES.items()},
        options=list(STOP_MODES),
        v1_only=True,
    ),
    GoeChargerSelectDescription(
        key="phase_mode",
        translation_key="phase_mode",
        value_key="phase_mode",
        setter="async_set_phase_mode",
        values=PHASE_MODES,
        states={option: option for option in PHASE_MODES},
        options=list(PHASE_MODES),
        v2_only=True,
    ),
    GoeChargerSelectDescription(
        key="force_state",
        translation_key="force_state",
        value_key="force_state",
        setter="async_set_force_state",
        values=FORCE_STATES,
        states={option: option for option in FORCE_STATES},
        options=list(FORCE_STATES),
        v2_only=True,
    ),
    GoeChargerSelectDescription(
        key="charging_mode",
        translation_key="charging_mode",
        value_key="charging_mode",
        setter="async_set_logic_mode",
        values=CHARGING_MODES,
        states={option: option for option in CHARGING_MODES},
        options=list(CHARGING_MODES),
        v2_only=True,
    ),
)


def _supported(
    coordinator: GoeChargerCoordinator, description: GoeChargerSelectDescription
) -> bool:
    v2 = coordinator.api.api_version is ApiVersion.V2
    if description.v1_only:
        return not v2
    if description.v2_only:
        # E.g. no phase switching on older chargers
        return v2 and (coordinator.data or {}).get(description.value_key) is not None
    return True


def _create_selects(
    coordinator: GoeChargerCoordinator, chargerName: str
) -> "list[GoeChargerSelect]":
    return [
        GoeChargerSelect(coordinator, chargerName, description)
        for description in SELECTS
        if _supported(coordinator, description)
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the selects of a charger set up in the UI."""
    # Remove selects the API of the charger does not support
    async_remove_unsupported(
        hass,
        "select",
        config_entry.data[CONF_NAME],
        [d.key for d in SELECTS if not _supported(config_entry.runtime_data, d)],
    )
    async_add_entities(
        _create_selects(config_entry.runtime_data, config_entry.data[CONF_NAME])
    )


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the selects of chargers from configuration.yaml."""
    if discovery_info is None:
        return
    entities: list[GoeChargerSelect] = []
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
