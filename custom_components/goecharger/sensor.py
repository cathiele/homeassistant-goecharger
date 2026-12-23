"""Platform for go-eCharger sensor integration."""
import logging
from typing import Any

from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfFrequency,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)

from homeassistant import core
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.const import EntityCategory
from homeassistant.util import slugify
from homeassistant.components.sensor import (
    SensorStateClass,
    SensorDeviceClass,
    SensorEntity
)



from .const import CONF_CHARGERS, DOMAIN, CONF_NAME, CONF_CORRECTION_FACTOR
from .coordinator import GoeChargerConfigEntry, GoeChargerCoordinator, entry_setting
from .entity import GoeChargerEntity, async_remove_unsupported
from .v2 import CABLE_LOCK_STATES, CHARGING_REASONS
from .status import (
    ACCESS_CONTROL,
    ADAPTER,
    CAR_STATUS,
    CHARGER_ERROR,
    STOP_MODE,
    UNKNOWN,
    UNKNOWN_ERROR,
)

# Read-only, updated by the coordinator: no limit.
PARALLEL_UPDATES = 0

AMPERE = UnitOfElectricCurrent.AMPERE
VOLT = UnitOfElectricPotential.VOLT
KILO_WATT = UnitOfPower.KILO_WATT
CARD_ID = 'Card ID'
PERCENT = PERCENTAGE

_LOGGER = logging.getLogger(__name__)

_sensorUnits: dict[str, dict[str, str | None]] = {
    'charger_temp': {'unit': UnitOfTemperature.CELSIUS},
    'charger_temp0': {'unit': UnitOfTemperature.CELSIUS},
    'charger_temp1': {'unit': UnitOfTemperature.CELSIUS},
    'charger_temp2': {'unit': UnitOfTemperature.CELSIUS},
    'charger_temp3': {'unit': UnitOfTemperature.CELSIUS},
    'p_l1': {'unit': KILO_WATT},
    'p_l2': {'unit': KILO_WATT},
    'p_l3': {'unit': KILO_WATT},
    'p_n': {'unit': KILO_WATT},
    'p_all': {'unit': KILO_WATT},
    'current_session_charged_energy': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'current_session_charged_energy_corrected': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'energy_total': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'energy_total_corrected': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'charge_limit': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'u_l1': {'unit': VOLT},
    'u_l2': {'unit': VOLT},
    'u_l3': {'unit': VOLT},
    'u_n': {'unit': VOLT},
    'i_l1': {'unit': AMPERE},
    'i_l2': {'unit': AMPERE},
    'i_l3': {'unit': AMPERE},
    'charger_max_current': {'unit': AMPERE},
    'charger_absolute_max_current': {'unit': AMPERE},
    'cable_lock_mode': {'unit': None},
    'cable_max_current': {'unit': AMPERE},
    'unlocked_by_card': {'unit': CARD_ID},
    'lf_l1': {'unit': PERCENT},
    'lf_l2': {'unit': PERCENT},
    'lf_l3': {'unit': PERCENT},
    'lf_n': {'unit': PERCENT},
    'car_status': {'unit': None},
    'allowed_current': {'unit': AMPERE},
    'charging_duration': {'unit': UnitOfTime.SECONDS},
    'power_average': {'unit': UnitOfPower.WATT},
    'session_energy_solar': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'session_energy_grid': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'session_energy_battery': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'session_energy_other': {'unit': UnitOfEnergy.KILO_WATT_HOUR},
    'wifi_signal': {'unit': SIGNAL_STRENGTH_DECIBELS_MILLIWATT},
    'grid_frequency': {'unit': UnitOfFrequency.HERTZ},
    'pv_data_grid': {'unit': UnitOfPower.WATT},
    'pv_data_pv': {'unit': UnitOfPower.WATT},
    'pv_data_battery': {'unit': UnitOfPower.WATT},
    'pv_data_age': {'unit': UnitOfTime.SECONDS},
}

# Decimals shown in the UI (the state keeps all decimals). Voltages and
# measured currents have decimals; the current settings are whole amperes.
_sensorDisplayPrecision = {
    'u_l1': 2,
    'u_l2': 2,
    'u_l3': 2,
    'u_n': 2,
    'i_l1': 2,
    'i_l2': 2,
    'i_l3': 2,
    'charger_max_current': 0,
    'charger_absolute_max_current': 0,
    'cable_max_current': 0,
    'allowed_current': 0,
    'charging_duration': 0,
    'power_average': 0,
    'grid_frequency': 2,
    'pv_data_grid': 0,
    'pv_data_pv': 0,
    'pv_data_battery': 0,
    'pv_data_age': 0,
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
    'allowed_current': SensorStateClass.MEASUREMENT,
    'power_average': SensorStateClass.MEASUREMENT,
    # Like the energy of the session: goes back to 0 for a new session
    'session_energy_solar': SensorStateClass.TOTAL_INCREASING,
    'session_energy_grid': SensorStateClass.TOTAL_INCREASING,
    'session_energy_battery': SensorStateClass.TOTAL_INCREASING,
    'session_energy_other': SensorStateClass.TOTAL_INCREASING,
    'wifi_signal': SensorStateClass.MEASUREMENT,
    'grid_frequency': SensorStateClass.MEASUREMENT,
    'pv_data_grid': SensorStateClass.MEASUREMENT,
    'pv_data_pv': SensorStateClass.MEASUREMENT,
    'pv_data_battery': SensorStateClass.MEASUREMENT,
}

_sensorDeviceClass = {
    'charging_reason': SensorDeviceClass.ENUM,
    'cable_lock_status': SensorDeviceClass.ENUM,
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
    'allowed_current': SensorDeviceClass.CURRENT,
    'charging_duration': SensorDeviceClass.DURATION,
    'power_average': SensorDeviceClass.POWER,
    'session_energy_solar': SensorDeviceClass.ENERGY,
    'session_energy_grid': SensorDeviceClass.ENERGY,
    'session_energy_battery': SensorDeviceClass.ENERGY,
    'session_energy_other': SensorDeviceClass.ENERGY,
    'wifi_signal': SensorDeviceClass.SIGNAL_STRENGTH,
    'grid_frequency': SensorDeviceClass.FREQUENCY,
    'pv_data_grid': SensorDeviceClass.POWER,
    'pv_data_pv': SensorDeviceClass.POWER,
    'pv_data_battery': SensorDeviceClass.POWER,
    'pv_data_age': SensorDeviceClass.DURATION,
}

# Possible states of the ENUM sensors, plus the value for an unknown code.
_sensorOptions = {
    'charging_reason': list(CHARGING_REASONS.values()),
    'cable_lock_status': list(CABLE_LOCK_STATES),
    'car_status': [*CAR_STATUS.values(), UNKNOWN],
    'charger_err': [*CHARGER_ERROR.values(), UNKNOWN_ERROR],
    'charger_access': [*ACCESS_CONTROL.values(), UNKNOWN],
    'stop_mode': [*STOP_MODE.values(), UNKNOWN],
    'adapter': [*ADAPTER.values(), UNKNOWN],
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
    'wifi_signal',
    'grid_frequency',
    'pv_data_grid',
    'pv_data_pv',
    'pv_data_battery',
    'pv_data_age',
}

# Rarely needed details: not enabled for new chargers, can be enabled on
# the device page. Entities that already exist keep their state.
# Firmware and serial number are also shown in the device info.
_disabledByDefaultSensors = {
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
    'firmware',
    'serial_number',
    'wifi_ssid',
    'wifi_enabled',
    'timezone_offset',
    'timezone_dst_offset',
    'wifi_signal',
    'grid_frequency',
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


# Only with the API v2 (added to the status by the coordinator)
_v2Sensors = ['charging_reason', 'allowed_current', 'charging_duration', 'power_average',
              'session_energy_solar', 'session_energy_grid', 'session_energy_battery', 'session_energy_other',
              'cable_lock_status', 'wifi_signal', 'grid_frequency']

# PV data received by the charger: only if Home Assistant sends it (option)
_pvDataSensors = ['pv_data_grid', 'pv_data_pv', 'pv_data_battery', 'pv_data_age']


def _sensor_names(coordinator: GoeChargerCoordinator) -> list[str]:
    data = coordinator.data or {}
    names = [*_sensors, *(s for s in _v2Sensors if s in data)]
    if coordinator.pv_data_sender is not None:
        names.extend(_pvDataSensors)
    return names


def _create_sensors_for_charger(
    chargerName: str, coordinator: GoeChargerCoordinator, correctionFactor: float
) -> list[GoeChargerSensor]:
    entities = []

    for sensor in _sensor_names(coordinator):

        _LOGGER.debug(f"adding Sensor: {sensor} for charger {chargerName}")
        sensorUnit = _sensorUnits.get(sensor, {}).get('unit')
        sensorStateClass = _sensorStateClass.get(sensor)
        sensorDeviceClass = _sensorDeviceClass.get(sensor)
        entities.append(
            GoeChargerSensor(
                coordinator,
                f"sensor.goecharger_{slugify(chargerName)}_{sensor}",
                chargerName, sensor, sensorUnit, sensorStateClass, sensorDeviceClass, correctionFactor
            )
        )

    return entities


async def async_setup_entry(
    hass: core.HomeAssistant,
    config_entry: GoeChargerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    _LOGGER.debug("setup sensors...")
    config = config_entry.as_dict()["data"]

    chargerName = config[CONF_NAME]

    correctionFactor = 1.0
    if (setting := entry_setting(config_entry, CONF_CORRECTION_FACTOR)) is not None:
        try:
            correctionFactor = float(setting)
        except:
            correctionFactor = 1.0 

    _LOGGER.debug(f"charger name: '{chargerName}'")
    _LOGGER.debug(f"config: '{config}'")
    # Remove sensors the API of the charger does not support
    names = _sensor_names(config_entry.runtime_data)
    async_remove_unsupported(
        hass, "sensor", chargerName, [s for s in [*_v2Sensors, *_pvDataSensors] if s not in names]
    )
    async_add_entities(
        _create_sensors_for_charger(chargerName, config_entry.runtime_data, correctionFactor)
    )


async def async_setup_platform(
    hass: core.HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up go-eCharger Sensor platform."""
    _LOGGER.debug("setup_platform")
    if discovery_info is None:
        return

    chargers = discovery_info[CONF_CHARGERS]

    entities: list[GoeChargerSensor] = []
    for charger in chargers:
        chargerName = charger[0][CONF_NAME]
        _LOGGER.debug(f"charger name: '{chargerName}'")
        _LOGGER.debug(f"charger[0]: '{charger[0]}'")
        correctionFactor = 1.0
        if CONF_CORRECTION_FACTOR in charger[0]:
            try:
                # Text in configuration.yaml
                correctionFactor = float(charger[0][CONF_CORRECTION_FACTOR])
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
    def __init__(
        self,
        coordinator: GoeChargerCoordinator,
        entity_id: str,
        chargerName: str,
        attribute: str,
        unit: str | None,
        stateClass: SensorStateClass | None,
        deviceClass: SensorDeviceClass | None,
        correctionFactor: float,
    ) -> None:
        """Initialize the go-eCharger sensor."""

        super().__init__(coordinator, chargerName)
        self.entity_id = entity_id
        self._attr_translation_key = attribute
        self._attribute = attribute
        self._attr_native_unit_of_measurement = unit
        self._attr_state_class = stateClass
        self._attr_device_class = deviceClass
        self._attr_options = _sensorOptions.get(attribute)
        self._attr_suggested_display_precision = _sensorDisplayPrecision.get(attribute)
        self.correctionFactor = correctionFactor
        if attribute in _diagnosticSensors:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if attribute in _disabledByDefaultSensors:
            self._attr_entity_registry_enabled_default = False



    @property
    def unique_id(self) -> str:
        """Return the unique_id of the sensor."""
        return f"{self._chargername}_{self._attribute}"


    @property
    def native_value(self) -> Any:
        """Return the value of the sensor."""
        if (self._attribute == 'energy_total_corrected'):
            return self.coordinator.data['energy_total'] * self.correctionFactor
        if (self._attribute == 'current_session_charged_energy_corrected'):
            return self.coordinator.data['current_session_charged_energy'] * self.correctionFactor   
        return self.coordinator.data[self._attribute]
