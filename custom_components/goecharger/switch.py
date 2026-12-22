"""Platform for go-eCharger switch integration."""
import logging
from homeassistant.components.switch import SwitchEntity
from homeassistant import core, config_entries
from homeassistant.util import slugify

from aiogoecharger import ApiVersion

from .const import DOMAIN, CONF_CHARGERS, CONF_NAME, CHARGER_API
from .entity import GoeChargerEntity, async_remove_unsupported

# One write at a time per platform: the charger handles one request at a time.
PARALLEL_UPDATES = 1

_LOGGER = logging.getLogger(__name__)

# Settings of the API v2: key in the status -> setter of the library
V2_SWITCHES = {
    "use_pv_surplus": "async_set_use_pv_surplus",
}


def _v2_supported(coordinator, key: str) -> bool:
    """Only with the API v2, if the charger reports the value."""
    return (
        coordinator.api.api_version is ApiVersion.V2
        and (coordinator.data or {}).get(key) is not None
    )


def _v2_switches(coordinator, chargerName):
    return [
        GoeChargerV2Switch(coordinator, chargerName, key, setter)
        for key, setter in V2_SWITCHES.items()
        if _v2_supported(coordinator, key)
    ]


async def async_setup_entry(
    hass: core.HomeAssistant,
    config_entry: config_entries.ConfigEntry,
    async_add_entities,
):
    _LOGGER.debug("setup switch...")
    _LOGGER.debug(repr(config_entry.as_dict()))
    config = config_entry.as_dict()["data"]

    chargerName = config[CONF_NAME]
    coordinator = config_entry.runtime_data

    entities = []

    attribute = "allow_charging"
    entities.append(
        GoeChargerSwitch(
            coordinator,
            hass,
            coordinator.api,
            f"switch.goecharger_{slugify(chargerName)}_{attribute}",
            chargerName,
            attribute,
        )
    )

    # Remove switches the API of the charger does not support
    async_remove_unsupported(
        hass, "switch", chargerName, [k for k in V2_SWITCHES if not _v2_supported(coordinator, k)]
    )
    entities.extend(_v2_switches(coordinator, chargerName))

    async_add_entities(entities)


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up go-eCharger Switch platform."""
    if discovery_info is None:
        return
    _LOGGER.debug("setup_platform")

    chargers = discovery_info[CONF_CHARGERS]
    chargerApi = discovery_info[CHARGER_API]

    entities = []

    for charger in chargers:
        chargerName = charger[0][CONF_NAME]

        attribute = "allow_charging"
        entities.append(
            GoeChargerSwitch(
                hass.data[DOMAIN]["coordinators"][chargerName],
                hass,
                chargerApi[chargerName],
                f"switch.goecharger_{slugify(chargerName)}_{attribute}",
                chargerName,
                    attribute,
            )
        )
        entities.extend(_v2_switches(hass.data[DOMAIN]["coordinators"][chargerName], chargerName))
    async_add_entities(entities)


class GoeChargerSwitch(GoeChargerEntity, SwitchEntity):
    def __init__(self, coordinator, hass, goeCharger, entity_id, chargerName, attribute):
        """Initialize the go-eCharger switch."""
        super().__init__(coordinator, chargerName)
        self.entity_id = entity_id
        self._attribute = attribute
        self._attr_translation_key = attribute
        self.hass = hass
        self._goeCharger = goeCharger
        self._state = None


    async def async_turn_on(self, **kwargs):
        """Turn the entity on."""
        # Writes the setting and refreshes the status
        await self.async_write_setting("async_set_allow_charging", True)

    async def async_turn_off(self, **kwargs):
        """Turn the entity off."""
        # Writes the setting and refreshes the status
        await self.async_write_setting("async_set_allow_charging", False)

    @property
    def unique_id(self):
        """Return the unique_id of the switch."""
        return f"{self._chargername}_{self._attribute}"


    @property
    def is_on(self):
        """Return the state of the switch."""
        return True if self.coordinator.data[self._attribute] == "on" else False


class GoeChargerV2Switch(GoeChargerEntity, SwitchEntity):
    """Setting of the API v2 that is on or off."""

    def __init__(self, coordinator, chargerName, key, setter):
        """Initialize the switch."""
        super().__init__(coordinator, chargerName)
        self.entity_id = f"switch.goecharger_{slugify(chargerName)}_{key}"
        self._attr_unique_id = f"{chargerName}_{key}"
        self._attr_translation_key = key
        self._key = key
        self._setter = setter

    @property
    def is_on(self) -> bool | None:
        """Return the setting."""
        return self.coordinator.data.get(self._key)

    async def async_turn_on(self, **kwargs) -> None:
        """Turn the setting on."""
        await self.async_write_setting(self._setter, True)

    async def async_turn_off(self, **kwargs) -> None:
        """Turn the setting off."""
        await self.async_write_setting(self._setter, False)
