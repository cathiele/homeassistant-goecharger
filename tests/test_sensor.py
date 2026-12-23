"""Tests for the go-eCharger sensors."""

import pytest

from goecharger import GoeCharger
from homeassistant.components.sensor import (
    ATTR_OPTIONS,
    ATTR_STATE_CLASS,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_UNIT_OF_MEASUREMENT,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .const import (
    CHARGER_NAME,
    FIXTURE_CHARGING,
    FIXTURE_CHARGING_10A,
    FIXTURE_CONNECTED,
    FIXTURE_IDLE,
    MOCK_CONFIG_ENTRY_DATA,
)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
@pytest.mark.parametrize(
    ("key", "state_class"),
    [
        ("energy_total", SensorStateClass.TOTAL_INCREASING),
        ("current_session_charged_energy", SensorStateClass.TOTAL_INCREASING),
        ("p_all", SensorStateClass.MEASUREMENT),
        ("p_l1", SensorStateClass.MEASUREMENT),
        ("i_l1", SensorStateClass.MEASUREMENT),
        ("u_l1", SensorStateClass.MEASUREMENT),
        ("lf_l1", SensorStateClass.MEASUREMENT),
        ("charger_temp", SensorStateClass.MEASUREMENT),
        ("car_status", None),
        ("charger_max_current", None),
        ("firmware", None),
    ],
)
async def test_state_class(
    hass: HomeAssistant, mock_charger, key: str, state_class
) -> None:
    """Test measurements have a state class, so statistics are recorded."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}")
    assert state.attributes.get(ATTR_STATE_CLASS) == state_class
    if key == "charger_temp":
        # Firmware 60.6 sends no temperature via API v1: unknown, not 0 °C
        assert state.state == "unknown"
    elif state_class is SensorStateClass.MEASUREMENT:
        float(state.state)


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data=MOCK_CONFIG_ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
@pytest.mark.parametrize(
    ("key", "device_class", "unit", "value"),
    [
        ("p_all", SensorDeviceClass.POWER, UnitOfPower.KILO_WATT, "1.31"),
        ("p_l1", SensorDeviceClass.POWER, UnitOfPower.KILO_WATT, None),
        ("u_l1", SensorDeviceClass.VOLTAGE, UnitOfElectricPotential.VOLT, None),
        ("i_l1", SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, None),
        ("lf_l1", SensorDeviceClass.POWER_FACTOR, PERCENTAGE, None),
        ("charger_temp", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS, None),
        ("energy_total", SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, None),
        ("charge_limit", SensorDeviceClass.ENERGY, UnitOfEnergy.KILO_WATT_HOUR, None),
        ("charger_max_current", SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, None),
        ("cable_max_current", SensorDeviceClass.CURRENT, UnitOfElectricCurrent.AMPERE, None),
        ("car_status", SensorDeviceClass.ENUM, None, "charging"),
        ("charger_err", SensorDeviceClass.ENUM, None, "OK"),
        ("adapter", SensorDeviceClass.ENUM, None, "No Adapter"),
        ("firmware", None, None, "60.6"),
        # A card number, not a measurement: shown as a timeline in the history
        ("unlocked_by_card", None, None, "0"),
    ],
)
async def test_device_class(
    hass: HomeAssistant, mock_charger, key, device_class, unit, value
) -> None:
    """Test device classes and units; the states are unchanged."""
    await _setup(hass)

    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}")
    assert state.attributes.get(ATTR_DEVICE_CLASS) == device_class
    assert state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) == unit
    if value is not None:
        assert state.state == value


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
@pytest.mark.parametrize("charger_fixture", [FIXTURE_CHARGING])
@pytest.mark.parametrize(
    ("key", "precision"),
    [
        ("u_l1", 2),
        ("u_l2", 2),
        ("u_l3", 2),
        ("u_n", 2),
        ("i_l1", 2),
        ("i_l2", 2),
        ("i_l3", 2),
        ("charger_max_current", 0),
        ("charger_absolute_max_current", 0),
        ("cable_max_current", 0),
    ],
)
async def test_display_precision(
    hass: HomeAssistant, mock_charger, key: str, precision
) -> None:
    """Test voltages and measured currents show 2 decimals, settings none."""
    await _setup(hass)

    entity_id = f"sensor.goecharger_{CHARGER_NAME}_{key}"
    entry = er.async_get(hass).async_get(entity_id)
    options = entry.options.get("sensor", {})
    assert options.get("suggested_display_precision") == precision
    # The state keeps the value of the charger.
    float(hass.states.get(entity_id).state)


@pytest.mark.parametrize(
    "charger_fixture",
    [FIXTURE_IDLE, FIXTURE_CONNECTED, FIXTURE_CHARGING, FIXTURE_CHARGING_10A],
)
@pytest.mark.parametrize(
    "key", ["car_status", "charger_err", "charger_access", "stop_mode", "adapter"]
)
async def test_enum_options(hass: HomeAssistant, mock_charger, key: str) -> None:
    """Test the state of every ENUM sensor is one of its options."""
    await _setup(hass)

    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}")
    assert state.state in state.attributes[ATTR_OPTIONS]


@pytest.mark.parametrize(
    ("key", "options"),
    [
        ("car_status", GoeCharger.GO_CAR_STATUS),
        ("charger_err", GoeCharger.GO_ERR),
        ("charger_access", GoeCharger.GO_ACCESS),
        ("stop_mode", GoeCharger.GO_STOP_MODE),
        ("adapter", GoeCharger.GO_ADAPTER),
    ],
)
async def test_enum_unknown_code(
    hass: HomeAssistant, mock_charger, key: str, options: dict
) -> None:
    """Test every text of the library and an unknown code are valid states."""
    await _setup(hass)

    state = hass.states.get(f"sensor.goecharger_{CHARGER_NAME}_{key}")
    assert set(options.values()) < set(state.attributes[ATTR_OPTIONS])
    assert {"unknown", "UNKNOWN"} & set(state.attributes[ATTR_OPTIONS])
