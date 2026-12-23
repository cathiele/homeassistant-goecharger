"""Number entities to change the settings of a go-eCharger."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aiogoecharger import ApiVersion
from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util import slugify

from .const import (
    CONF_CHARGERS,
    CONF_MAX_CURRENT_LIMIT,
    CONF_NAME,
    DEFAULT_MAX_CURRENT_LIMIT,
    DOMAIN,
)
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator, entry_setting
from .entity import GoeChargerEntity, async_remove_unsupported

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1


def _max_current_limit(data: dict[str, Any]) -> int:
    """Return the highest max current the settings, cable and adapter allow."""
    limits = [data.get("charger_absolute_max_current") or 32]
    if data.get("cable_max_current"):
        # Current coding of the connected cable, 0 = no cable
        limits.append(data["cable_max_current"])
    if data.get("adapter") == "16A-Adapter":
        limits.append(16)
    return max(6, min(limits))


@dataclass(frozen=True, kw_only=True)
class GoeChargerNumberDescription(NumberEntityDescription):
    """Setting of the charger that is changed with a number."""

    value_key: str
    setter: str
    convert: Callable[[float], int | float]
    # Upper limit that depends on the charger's status.
    max_value_fn: Callable[[dict[str, Any]], float] | None = None
    # Limited to the highest current the charger supports (16 A or 32 A).
    current: bool = False
    # Only with the API v2, if the charger reports the value
    v2_only: bool = False


NUMBERS = (
    GoeChargerNumberDescription(
        key="max_current",
        translation_key="max_current",
        value_key="charger_max_current",
        # Same as the set_max_current service: temporary value (amx), which
        # the charger does not write to its flash memory.
        setter="async_set_current",
        convert=int,
        max_value_fn=_max_current_limit,
        current=True,
        native_min_value=6,
        native_max_value=32,
        native_step=1,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=NumberDeviceClass.CURRENT,
        mode=NumberMode.SLIDER,
    ),
    GoeChargerNumberDescription(
        key="absolute_max_current",
        translation_key="absolute_max_current",
        value_key="charger_absolute_max_current",
        setter="async_set_absolute_max_current",
        convert=int,
        current=True,
        native_min_value=6,
        native_max_value=32,
        native_step=1,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=NumberDeviceClass.CURRENT,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    GoeChargerNumberDescription(
        key="charge_limit",
        translation_key="charge_limit",
        value_key="charge_limit",
        setter="async_set_charge_limit",
        convert=float,
        # 0 = no limit
        native_min_value=0,
        native_max_value=100,
        native_step=0.1,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=NumberDeviceClass.ENERGY,
        mode=NumberMode.BOX,
    ),
    GoeChargerNumberDescription(
        key="eco_max_price",
        translation_key="eco_max_price",
        value_key="eco_max_price",
        setter="async_set_eco_max_price",
        convert=float,
        # Prices can be negative
        native_min_value=-100,
        native_max_value=100,
        native_step=0.1,
        native_unit_of_measurement="ct/kWh",
        mode=NumberMode.BOX,
        v2_only=True,
    ),
    GoeChargerNumberDescription(
        key="pv_starting_power",
        translation_key="pv_starting_power",
        value_key="pv_starting_power",
        setter="async_set_pv_starting_power",
        convert=float,
        native_min_value=0,
        native_max_value=22000,
        native_step=10,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=NumberDeviceClass.POWER,
        mode=NumberMode.BOX,
        v2_only=True,
    ),
    GoeChargerNumberDescription(
        key="daily_trip_energy",
        translation_key="daily_trip_energy",
        value_key="daily_trip_energy",
        setter="async_set_daily_trip_energy",
        convert=float,
        native_min_value=0,
        native_max_value=100,
        native_step=0.1,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=NumberDeviceClass.ENERGY,
        mode=NumberMode.BOX,
        v2_only=True,
    ),
)


def _supported(
    coordinator: GoeChargerCoordinator, description: GoeChargerNumberDescription
) -> bool:
    if description.v2_only:
        return (
            coordinator.api.api_version is ApiVersion.V2
            and (coordinator.data or {}).get(description.value_key) is not None
        )
    return True


def _create_numbers(
    coordinator: GoeChargerCoordinator,
    chargerName: str,
    max_current_limit: int = DEFAULT_MAX_CURRENT_LIMIT,
) -> list[GoeChargerNumber]:
    return [
        GoeChargerNumber(coordinator, chargerName, description, max_current_limit)
        for description in NUMBERS
        if _supported(coordinator, description)
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the numbers of a charger set up in the UI."""
    # Remove numbers the API of the charger does not support
    async_remove_unsupported(
        hass,
        "number",
        config_entry.data[CONF_NAME],
        [d.key for d in NUMBERS if not _supported(config_entry.runtime_data, d)],
    )
    async_add_entities(
        _create_numbers(
            config_entry.runtime_data,
            config_entry.data[CONF_NAME],
            entry_setting(config_entry, CONF_MAX_CURRENT_LIMIT, DEFAULT_MAX_CURRENT_LIMIT),
        )
    )


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the numbers of chargers from configuration.yaml."""
    if discovery_info is None:
        return
    entities: list[GoeChargerNumber] = []
    for charger in discovery_info[CONF_CHARGERS]:
        chargerName = charger[0][CONF_NAME]
        entities.extend(
            _create_numbers(hass.data[DOMAIN]["coordinators"][chargerName], chargerName)
        )
    async_add_entities(entities)


class GoeChargerNumber(GoeChargerEntity, NumberEntity):
    """Setting of a charger as number."""

    entity_description: GoeChargerNumberDescription

    def __init__(
        self,
        coordinator: GoeChargerCoordinator,
        chargerName: str,
        description: GoeChargerNumberDescription,
        max_current_limit: int,
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, chargerName)
        self.entity_description = description
        self._max_current_limit = max_current_limit
        self.entity_id = f"number.goecharger_{slugify(chargerName)}_{description.key}"
        self._attr_unique_id = f"{chargerName}_{description.key}"

    @property
    def native_value(self) -> float | None:
        """Return the current setting."""
        return self.coordinator.data.get(self.entity_description.value_key)

    @property
    def highest_current(self) -> int:
        """Highest current of the charger: 16 A (11 kW) or 32 A (22 kW).

        From the variant the charger reports (API v2), otherwise from the
        setting (the API v1 does not report it).
        """
        highest: dict[int | None, int] = {11: 16, 22: 32}
        return highest.get(self.coordinator.variant, self._max_current_limit)

    @property
    def native_max_value(self) -> float:
        """Return the upper limit, which can depend on the charger."""
        max_value = self.entity_description.native_max_value
        if TYPE_CHECKING:
            # Every number has an upper limit
            assert max_value is not None
        limits = [max_value]
        if self.entity_description.current:
            limits.append(self.highest_current)
        max_value_fn = self.entity_description.max_value_fn
        if max_value_fn and self.coordinator.data:
            limits.append(max_value_fn(self.coordinator.data))
        return min(limits)

    async def async_set_native_value(self, value: float) -> None:
        """Write the setting to the charger."""
        await self.async_write_setting(
            self.entity_description.setter, self.entity_description.convert(value)
        )
