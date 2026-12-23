"""Time entities to change the settings of a go-eCharger."""

from dataclasses import dataclass
from datetime import time

from aiogoecharger import ApiVersion
from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util import slugify

from .const import CONF_CHARGERS, CONF_NAME, DOMAIN
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator
from .entity import GoeChargerEntity, async_remove_unsupported

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class GoeChargerTimeDescription(TimeEntityDescription):
    """Setting of the charger that is changed with a time (API v2 only)."""

    value_key: str
    setter: str


TIMES = (
    GoeChargerTimeDescription(
        key="daily_trip_time",
        translation_key="daily_trip_time",
        value_key="daily_trip_time",
        setter="async_set_daily_trip_time",
    ),
)


def _supported(
    coordinator: GoeChargerCoordinator, description: GoeChargerTimeDescription
) -> bool:
    """Only with the API v2, if the charger reports the value."""
    return (
        coordinator.api.api_version is ApiVersion.V2
        and (coordinator.data or {}).get(description.value_key) is not None
    )


def _create_times(coordinator: GoeChargerCoordinator, chargerName: str) -> list[GoeChargerTime]:
    return [
        GoeChargerTime(coordinator, chargerName, description)
        for description in TIMES
        if _supported(coordinator, description)
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the times of a charger set up in the UI."""
    # Remove times the API of the charger does not support
    async_remove_unsupported(
        hass,
        "time",
        config_entry.data[CONF_NAME],
        [d.key for d in TIMES if not _supported(config_entry.runtime_data, d)],
    )
    async_add_entities(_create_times(config_entry.runtime_data, config_entry.data[CONF_NAME]))


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the times of chargers from configuration.yaml."""
    if discovery_info is None:
        return
    entities: list[GoeChargerTime] = []
    for charger in discovery_info[CONF_CHARGERS]:
        chargerName = charger[0][CONF_NAME]
        entities.extend(
            _create_times(hass.data[DOMAIN]["coordinators"][chargerName], chargerName)
        )
    async_add_entities(entities)


class GoeChargerTime(GoeChargerEntity, TimeEntity):
    """Setting of a charger as time."""

    entity_description: GoeChargerTimeDescription

    def __init__(
        self,
        coordinator: GoeChargerCoordinator,
        chargerName: str,
        description: GoeChargerTimeDescription,
    ) -> None:
        """Initialize the time."""
        super().__init__(coordinator, chargerName)
        self.entity_description = description
        self.entity_id = f"time.goecharger_{slugify(chargerName)}_{description.key}"
        self._attr_unique_id = f"{chargerName}_{description.key}"

    @property
    def native_value(self) -> time | None:
        """Return the current setting."""
        value: time | None = self.coordinator.data.get(self.entity_description.value_key)
        return value

    async def async_set_value(self, value: time) -> None:
        """Write the setting to the charger."""
        await self.async_write_setting(self.entity_description.setter, value)
