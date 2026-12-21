"""Platform for go-eCharger sensor integration."""
import logging
from homeassistant.const import (
    UnitOfTemperature,
    UnitOfEnergy
)

from homeassistant import core, config_entries

try:
    from homeassistant.const import EntityCategory
except ImportError:  # older Home Assistant versions
    from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import slugify
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.components.sensor import (
    SensorStateClass,
    SensorDeviceClass,
    SensorEntity
)


from .const import CONF_CHARGERS, DOMAIN, CONF_NAME, CONF_CORRECTION_FACTOR

AMPERE = 'A'
VOLT = 'V'
UnitOfEnergy.KILO_WATT = 'kW'
CARD_ID = 'Card ID'
PERCENT = '%'

_LOGGER = logging.getLogger(__name__)

_sensorUnits = {
    'charger_temp': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp'},
    'charger_temp0': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 0'},
    'charger_temp1': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 1'},
    'charger_temp2': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 2'},
    'charger_temp3': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 3'},
    'p_l1': {'unit': UnitOfEnergy.KILO_WATT, 'name': 'Power L1'},
    'p_l2': {'unit': UnitOfEnergy.KILO_WATT, 'name': 'Power L2'},
    'p_l3': {'unit': UnitOfEnergy.KILO_WATT, 'name': 'Power L3'},
    'p_n': {'unit': UnitOfEnergy.KILO_WATT, 'name': 'Power N'},
    'p_all': {'unit': UnitOfEnergy.KILO_WATT, 'name': 'Power All'},
    'current_session_charged_energy': {'unit': UnitOfEnergy.KILO_WATT_HOUR, 'name': 'Current Session charged'},
    'current_session_charged_energy_corrected': {'unit': UnitOfEnergy.KILO_WATT_HOUR, 'name': 'Current Session charged corrected'},
    'energy_total': {'unit': UnitOfEnergy.KILO_WATT_HOUR, 'name': 'Total Charged'},
    'energy_total_corrected': {'unit': UnitOfEnergy.KILO_WATT_HOUR, 'name': 'Total Charged corrected'},
    'charge_limit': {'unit': UnitOfEnergy.KILO_WATT_HOUR, 'name': 'Charge limit'},
    'u_l1': {'unit': VOLT, 'name': 'Voltage L1'},
    'u_l2': {'unit': VOLT, 'name': 'Voltage L2'},
    'u_l3': {'unit': VOLT, 'name': 'Voltage L3'},
    'u_n': {'unit': VOLT, 'name': 'Voltage N'},
    'i_l1': {'unit': AMPERE, 'name': 'Current L1'},
    'i_l2': {'unit': AMPERE, 'name': 'Current L2'},
    'i_l3': {'unit': AMPERE, 'name': 'Current L3'},
    'charger_max_current': {'unit': AMPERE, 'name': 'Charger max current setting'},
    'charger_absolute_max_current': {'unit': AMPERE, 'name': 'Charger absolute max current setting'},
    'cable_lock_mode': {'unit': '', 'name': 'Cable lock mode'},
    'cable_max_current': {'unit': AMPERE, 'name': 'Cable max current'},
    'unlocked_by_card': {'unit': CARD_ID, 'name': 'Card used'},
    'lf_l1': {'unit': PERCENT, 'name': 'Power factor L1'},
    'lf_l2': {'unit': PERCENT, 'name': 'Power factor L2'},
    'lf_l3': {'unit': PERCENT, 'name': 'Power factor L3'},
    'lf_n': {'unit': PERCENT, 'name': 'Loadfactor N'},
    'car_status': {'unit': '', 'name': 'Status'}
}

_sensorStateClass = {
    'energy_total': SensorStateClass.TOTAL_INCREASING,
    'energy_total_corrected': SensorStateClass.TOTAL_INCREASING,
    'current_session_charged_energy': SensorStateClass.TOTAL_INCREASING,
    'current_session_charged_energy_corrected': SensorStateClass.TOTAL_INCREASING,
    # Measurements: enables long-term statistics.
    'charger_temp': SensorStateClass.MEASUREMENT,
    'charger_temp0': SensorStateClass.MEASUREMENT,
    'charger_temp1': SensorStateClass.MEASUREMENT,
    'charger_temp2': SensorStateClass.MEASUREMENT,
    'charger_temp3': SensorStateClass.MEASUREMENT,
    'u_l1': SensorStateClass.MEASUREMENT,
    'u_l2': SensorStateClass.MEASUREMENT,
    'u_l3': SensorStateClass.MEASUREMENT,
    'u_n': SensorStateClass.MEASUREMENT,
    'i_l1': SensorStateClass.MEASUREMENT,
    'i_l2': SensorStateClass.MEASUREMENT,
    'i_l3': SensorStateClass.MEASUREMENT,
    'p_l1': SensorStateClass.MEASUREMENT,
    'p_l2': SensorStateClass.MEASUREMENT,
    'p_l3': SensorStateClass.MEASUREMENT,
    'p_n': SensorStateClass.MEASUREMENT,
    'p_all': SensorStateClass.MEASUREMENT,
    'lf_l1': SensorStateClass.MEASUREMENT,
    'lf_l2': SensorStateClass.MEASUREMENT,
    'lf_l3': SensorStateClass.MEASUREMENT,
    'lf_n': SensorStateClass.MEASUREMENT,
}

_sensorDeviceClass = {
    'energy_total': SensorDeviceClass.ENERGY,
    'energy_total_corrected': SensorDeviceClass.ENERGY,
    'current_session_charged_energy': SensorDeviceClass.ENERGY,
    'current_session_charged_energy_corrected': SensorDeviceClass.ENERGY
}

# Technical details: shown under "Diagnostic" on the device page and not
# added to automatically generated dashboards.
_diagnosticSensors = {
    'pre_contactor_l1',
    'pre_contactor_l2',
    'pre_contactor_l3',
    'post_contactor_l1',
    'post_contactor_l2',
    'post_contactor_l3',
    'charger_temp0',
    'charger_temp1',
    'charger_temp2',
    'charger_temp3',
    'adapter',
    'wifi',
    'firmware',
    'serial_number',
    'wifi_ssid',
    'wifi_enabled',
    'timezone_offset',
    'timezone_dst_offset',
}

_sensors = [
    'car_status',
    'charger_max_current',
    'charger_absolute_max_current',
    'charger_err',
    'charger_access',
    'stop_mode',
    'cable_lock_mode',
    'cable_max_current',
    'pre_contactor_l1',
    'pre_contactor_l2',
    'pre_contactor_l3',
    'post_contactor_l1',
    'post_contactor_l2',
    'post_contactor_l3',
    'charger_temp',
    'charger_temp0',
    'charger_temp1',
    'charger_temp2',
    'charger_temp3',
    'current_session_charged_energy',
    'current_session_charged_energy_corrected',
    'charge_limit',
    'adapter',
    'unlocked_by_card',
    'energy_total',
    'energy_total_corrected',
    'wifi',

    'u_l1',
    'u_l2',
    'u_l3',
    'u_n',
    'i_l1',
    'i_l2',
    'i_l3',
    'p_l1',
    'p_l2',
    'p_l3',
    'p_n',
    'p_all',
    'lf_l1',
    'lf_l2',
    'lf_l3',
    'lf_n',

    'firmware',
    'serial_number',
    'wifi_ssid',
    'wifi_enabled',
    'timezone_offset',
    'timezone_dst_offset',
]


def _create_sensors_for_charger(chargerName, hass, correctionFactor):
    entities = []

    for sensor in _sensors:

        _LOGGER.debug(f"adding Sensor: {sensor} for charger {chargerName}")
        sensorUnit = _sensorUnits.get(sensor).get('unit') if _sensorUnits.get(sensor) else ''
        sensorName = _sensorUnits.get(sensor).get('name') if _sensorUnits.get(sensor) else sensor
        sensorStateClass = _sensorStateClass[sensor] if sensor in _sensorStateClass else ''
        sensorDeviceClass = _sensorDeviceClass[sensor] if sensor in _sensorDeviceClass else ''
        entities.append(
            GoeChargerSensor(
                hass.data[DOMAIN]["coordinators"][chargerName],
                f"sensor.goecharger_{slugify(chargerName)}_{sensor}",
                chargerName, sensorName, sensor, sensorUnit, sensorStateClass, sensorDeviceClass, correctionFactor
            )
        )

    return entities


async def async_setup_entry(
    hass: core.HomeAssistant,
    config_entry: config_entries.ConfigEntry,
    async_add_entities,
):
    _LOGGER.debug("setup sensors...")
    config = config_entry.as_dict()["data"]

    chargerName = config[CONF_NAME]

    correctionFactor = 1.0
    if CONF_CORRECTION_FACTOR in config:
        try:
            correctionFactor = float(config[CONF_CORRECTION_FACTOR])
        except:
            correctionFactor = 1.0 

    _LOGGER.debug(f"charger name: '{chargerName}'")
    _LOGGER.debug(f"config: '{config}'")
    async_add_entities(_create_sensors_for_charger(chargerName, hass, correctionFactor))


async def async_setup_platform(hass, config, async_add_entities, discovery_info=None):
    """Set up go-eCharger Sensor platform."""
    _LOGGER.debug("setup_platform")
    if discovery_info is None:
        return

    chargers = discovery_info[CONF_CHARGERS]

    entities = []
    for charger in chargers:
        chargerName = charger[0][CONF_NAME]
        _LOGGER.debug(f"charger name: '{chargerName}'")
        _LOGGER.debug(f"charger[0]: '{charger[0]}'")
        correctionFactor = 1.0
        if CONF_CORRECTION_FACTOR in charger[0]:
            try:
                correctionFactor = charger[0][CONF_CORRECTION_FACTOR]
            except:
                _LOGGER.warning("can't parse correctionFactor. Using 1.0")
                correctionFactor = 1.0

        entities.extend(_create_sensors_for_charger(chargerName, hass, correctionFactor))

    async_add_entities(entities)


class GoeChargerSensor(CoordinatorEntity, SensorEntity):
    def __init__(self, coordinator, entity_id, chargerName, name, attribute, unit, stateClass, deviceClass, correctionFactor):
        """Initialize the go-eCharger sensor."""

        super().__init__(coordinator)
        self._chargername = chargerName
        self.entity_id = entity_id
        self._name = name
        self._attribute = attribute
        self._unit = unit
        self._attr_state_class = stateClass
        self._attr_device_class = deviceClass
        self.correctionFactor = correctionFactor
        if attribute in _diagnosticSensors:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC


    @property
    def device_info(self):
        return {
            "identifiers": {
                # Serial numbers are unique identifiers within a specific domain
                (DOMAIN, self._chargername)
            },
            "name": self._chargername,
            "manufacturer": "go-e",
            "model": "HOME",
        }

    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def unique_id(self):
        """Return the unique_id of the sensor."""
        return f"{self._chargername}_{self._attribute}"

    @property
    def available(self):
        """Return True if data for this charger has been fetched."""
        return (
            super().available
            and self.coordinator.data is not None
        )

    @property
    def state(self):
        """Return the state of the sensor."""
        if (self._attribute == 'energy_total_corrected'):
            return self.coordinator.data['energy_total'] * self.correctionFactor
        if (self._attribute == 'current_session_charged_energy_corrected'):
            return self.coordinator.data['current_session_charged_energy'] * self.correctionFactor   
        return self.coordinator.data[self._attribute]

    @property
    def unit_of_measurement(self):
        """Return the unit of measurement."""
        return self._unit
