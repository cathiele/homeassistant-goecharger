"""Platform for go-eCharger sensor integration."""
import logging
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)

from homeassistant import core, config_entries
from homeassistant.const import EntityCategory
from homeassistant.util import slugify
from homeassistant.components.sensor import (
    SensorStateClass,
    SensorDeviceClass,
    SensorEntity
)


from goecharger import GoeCharger

from .const import CONF_CHARGERS, DOMAIN, CONF_NAME, CONF_CORRECTION_FACTOR
from .entity import GoeChargerEntity

# Read-only, updated by the coordinator: no limit.
PARALLEL_UPDATES = 0

AMPERE = UnitOfElectricCurrent.AMPERE
VOLT = UnitOfElectricPotential.VOLT
KILO_WATT = UnitOfPower.KILO_WATT
CARD_ID = 'Card ID'
PERCENT = PERCENTAGE

_LOGGER = logging.getLogger(__name__)

_sensorUnits = {
    'charger_temp': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp'},
    'charger_temp0': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 0'},
    'charger_temp1': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 1'},
    'charger_temp2': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 2'},
    'charger_temp3': {'unit': UnitOfTemperature.CELSIUS, 'name': 'Charger Temp 3'},
    'p_l1': {'unit': KILO_WATT, 'name': 'Power L1'},
    'p_l2': {'unit': KILO_WATT, 'name': 'Power L2'},
    'p_l3': {'unit': KILO_WATT, 'name': 'Power L3'},
    'p_n': {'unit': KILO_WATT, 'name': 'Power N'},
    'p_all': {'unit': KILO_WATT, 'name': 'Power All'},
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
    'cable_lock_mode': {'unit': None, 'name': 'Cable lock mode'},
    'cable_max_current': {'unit': AMPERE, 'name': 'Cable max current'},
    'unlocked_by_card': {'unit': CARD_ID, 'name': 'Card used'},
    'lf_l1': {'unit': PERCENT, 'name': 'Power factor L1'},
    'lf_l2': {'unit': PERCENT, 'name': 'Power factor L2'},
    'lf_l3': {'unit': PERCENT, 'name': 'Power factor L3'},
    'lf_n': {'unit': PERCENT, 'name': 'Loadfactor N'},
    'car_status': {'unit': None, 'name': 'Status'}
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
    'car_status': SensorDeviceClass.ENUM,
    'charger_err': SensorDeviceClass.ENUM,
    'charger_access': SensorDeviceClass.ENUM,
    'stop_mode': SensorDeviceClass.ENUM,
    'adapter': SensorDeviceClass.ENUM,
    'charger_max_current': SensorDeviceClass.CURRENT,
    'charger_absolute_max_current': SensorDeviceClass.CURRENT,
    'cable_max_current': SensorDeviceClass.CURRENT,
    'charger_temp': SensorDeviceClass.TEMPERATURE,
    'charger_temp0': SensorDeviceClass.TEMPERATURE,
    'charger_temp1': SensorDeviceClass.TEMPERATURE,
    'charger_temp2': SensorDeviceClass.TEMPERATURE,
    'charger_temp3': SensorDeviceClass.TEMPERATURE,
    'current_session_charged_energy': SensorDeviceClass.ENERGY,
    'current_session_charged_energy_corrected': SensorDeviceClass.ENERGY,
    'charge_limit': SensorDeviceClass.ENERGY,
    'energy_total': SensorDeviceClass.ENERGY,
    'energy_total_corrected': SensorDeviceClass.ENERGY,
    'u_l1': SensorDeviceClass.VOLTAGE,
    'u_l2': SensorDeviceClass.VOLTAGE,
    'u_l3': SensorDeviceClass.VOLTAGE,
    'u_n': SensorDeviceClass.VOLTAGE,
    'i_l1': SensorDeviceClass.CURRENT,
    'i_l2': SensorDeviceClass.CURRENT,
    'i_l3': SensorDeviceClass.CURRENT,
    'p_l1': SensorDeviceClass.POWER,
    'p_l2': SensorDeviceClass.POWER,
    'p_l3': SensorDeviceClass.POWER,
    'p_n': SensorDeviceClass.POWER,
    'p_all': SensorDeviceClass.POWER,
    'lf_l1': SensorDeviceClass.POWER_FACTOR,
    'lf_l2': SensorDeviceClass.POWER_FACTOR,
    'lf_l3': SensorDeviceClass.POWER_FACTOR,
    'lf_n': SensorDeviceClass.POWER_FACTOR,
}

# Possible states of the ENUM sensors: the texts of the library, unchanged,
# plus the value it reports for an unknown code.
_sensorOptions = {
    'car_status': [*GoeCharger.GO_CAR_STATUS.values(), 'unknown'],
    'charger_err': [*GoeCharger.GO_ERR.values(), 'UNKNOWN'],
    'charger_access': [*GoeCharger.GO_ACCESS.values(), 'unknown'],
    'stop_mode': [*GoeCharger.GO_STOP_MODE.values(), 'unknown'],
    'adapter': [*GoeCharger.GO_ADAPTER.values(), 'unknown'],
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


def _create_sensors_for_charger(chargerName, coordinator, correctionFactor):
    entities = []

    for sensor in _sensors:

        _LOGGER.debug(f"adding Sensor: {sensor} for charger {chargerName}")
        sensorUnit = _sensorUnits.get(sensor).get('unit') if _sensorUnits.get(sensor) else None
        sensorName = _sensorUnits.get(sensor).get('name') if _sensorUnits.get(sensor) else sensor
        sensorStateClass = _sensorStateClass.get(sensor)
        sensorDeviceClass = _sensorDeviceClass.get(sensor)
        entities.append(
            GoeChargerSensor(
                coordinator,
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
    async_add_entities(
        _create_sensors_for_charger(chargerName, config_entry.runtime_data, correctionFactor)
    )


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

        entities.extend(
            _create_sensors_for_charger(
                chargerName, hass.data[DOMAIN]["coordinators"][chargerName], correctionFactor
            )
        )

    async_add_entities(entities)


class GoeChargerSensor(GoeChargerEntity, SensorEntity):
    def __init__(self, coordinator, entity_id, chargerName, name, attribute, unit, stateClass, deviceClass, correctionFactor):
        """Initialize the go-eCharger sensor."""

        super().__init__(coordinator, chargerName)
        self.entity_id = entity_id
        self._name = name
        self._attribute = attribute
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = stateClass
        self._attr_device_class = deviceClass
        self._attr_options = _sensorOptions.get(attribute)
        self.correctionFactor = correctionFactor
        if attribute in _diagnosticSensors:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC



    @property
    def name(self):
        """Return the name of the sensor."""
        return self._name

    @property
    def unique_id(self):
        """Return the unique_id of the sensor."""
        return f"{self._chargername}_{self._attribute}"


    @property
    def native_value(self):
        """Return the value of the sensor."""
        if (self._attribute == 'energy_total_corrected'):
            return self.coordinator.data['energy_total'] * self.correctionFactor
        if (self._attribute == 'current_session_charged_energy_corrected'):
            return self.coordinator.data['current_session_charged_energy'] * self.correctionFactor   
        return self.coordinator.data[self._attribute]
