"""PV surplus data from Home Assistant sensors, sent to the charger (ids, beta)."""

import logging
from datetime import timedelta

import pytest
from aiogoecharger import GoeChargerError
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.goecharger.const import DOMAIN
from custom_components.goecharger.diagnostics import async_get_config_entry_diagnostics
from custom_components.goecharger.pv_data import PvData, read_pv_data, sensor_problem

from .const import CHARGER_HOST, MOCK_CONFIG_ENTRY_DATA
from .test_api_version import V2_HOST, _add, chargers  # noqa: F401

GRID = "sensor.grid"
IMPORT = "sensor.grid_import"
EXPORT = "sensor.grid_export"
PV = "sensor.pv"
BATTERY = "sensor.battery"
CHARGE = "sensor.battery_charge"
DISCHARGE = "sensor.battery_discharge"

SINGLE = {"grid_mode": "single", "grid_power": GRID, "grid_invert": False, "battery_mode": "none"}
SETTINGS = {
    "scan_interval": 20,
    "correction_factor": "1.0",
    "max_current_limit": 16,
    "pv_data": True,
    **SINGLE,
    "pv_power": PV,
}


def _power(hass: HomeAssistant, entity_id: str, value, unit: str = "W") -> None:
    hass.states.async_set(
        entity_id, str(value), {"unit_of_measurement": unit, "device_class": "power"}
    )


async def _add_with_options(hass: HomeAssistant, options: dict) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="new",
        data={**MOCK_CONFIG_ENTRY_DATA, "name": "new", "host": V2_HOST, "api_version": "v2"},
        options=options,
        unique_id="new",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _tick(hass: HomeAssistant, seconds: int = 5) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


# --- reading the sensors ---


@pytest.mark.parametrize(
    ("value", "unit", "invert", "watts"),
    [
        (-1200, "W", False, -1200),
        (1.5, "kW", False, 1500),
        (800, "W", True, -800),
        (-0.25, "kW", True, 250),
    ],
)
async def test_grid_single(hass: HomeAssistant, value, unit, invert, watts) -> None:
    """One grid sensor: converted to W, sign inverted if chosen."""
    _power(hass, GRID, value, unit)
    data = read_pv_data(hass, {**SINGLE, "grid_invert": invert})
    assert data == PvData(watts, None, None)


@pytest.mark.parametrize(
    ("imported", "exported", "watts"), [(500, 0, 500), (0, 1500, -1500), (100, 300, -200)]
)
async def test_grid_split(hass: HomeAssistant, imported, exported, watts) -> None:
    """Two positive grid sensors: from the grid minus to the grid."""
    _power(hass, IMPORT, imported)
    _power(hass, EXPORT, exported)
    data = read_pv_data(hass, {"grid_mode": "split", "grid_import": IMPORT, "grid_export": EXPORT})
    assert data is not None and data.grid == watts


async def test_battery(hass: HomeAssistant) -> None:
    """Battery with a sign (inverted) or with two positive sensors."""
    _power(hass, GRID, 0)
    _power(hass, BATTERY, 300)
    single = {**SINGLE, "battery_mode": "single", "battery_power": BATTERY}
    assert read_pv_data(hass, single).battery == 300
    assert read_pv_data(hass, {**single, "battery_invert": True}).battery == -300

    _power(hass, CHARGE, 0.4, "kW")
    _power(hass, DISCHARGE, 0)
    split = {**SINGLE, "battery_mode": "split", "battery_charge": CHARGE, "battery_discharge": DISCHARGE}
    assert read_pv_data(hass, split).battery == -400


async def test_missing_values(hass: HomeAssistant) -> None:
    """No grid value: nothing; no PV or battery value: left out."""
    settings = {**SINGLE, "pv_power": PV, "battery_mode": "single", "battery_power": BATTERY}
    assert read_pv_data(hass, settings) is None
    _power(hass, GRID, "unavailable")
    assert read_pv_data(hass, settings) is None
    _power(hass, GRID, "abc")
    assert read_pv_data(hass, settings) is None
    _power(hass, GRID, 100, "Wh")
    assert read_pv_data(hass, settings) is None
    _power(hass, GRID, "nan")
    assert read_pv_data(hass, settings) is None

    _power(hass, GRID, 100)
    _power(hass, PV, "unknown")
    assert read_pv_data(hass, settings) == PvData(100, None, None)
    _power(hass, IMPORT, 100)
    split = {"grid_mode": "split", "grid_import": IMPORT, "grid_export": EXPORT}
    assert read_pv_data(hass, split) is None


async def test_house(hass: HomeAssistant) -> None:
    """House consumption: grid + PV + battery."""
    assert PvData(-1200, 2500, 300).house == 1600
    assert PvData(500, None, None).house == 500


async def test_sensor_problem(hass: HomeAssistant) -> None:
    _power(hass, GRID, 100)
    _power(hass, "sensor.energy", 5, "kWh")
    _power(hass, PV, "unavailable")
    assert sensor_problem(hass, GRID) is None
    assert sensor_problem(hass, "sensor.none") == "sensor_not_found"
    assert sensor_problem(hass, "sensor.energy") == "sensor_not_power"
    assert sensor_problem(hass, PV) == "sensor_no_value"


# --- options ---


async def test_options_flow(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Switch on, choose modes and sensors, check the values, save: data is sent."""
    _, v2_status = chargers
    _power(hass, IMPORT, 0)
    _power(hass, EXPORT, 1.2, "kW")
    _power(hass, PV, 2500)
    _power(hass, CHARGE, 0)
    _power(hass, DISCHARGE, 300)
    entry = await _add(hass, "new", V2_HOST, "v2")

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "pv_data" in [str(key) for key in result["data_schema"].schema]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 20, "correction_factor": "1.0", "max_current_limit": "16", "pv_data": True},
    )
    assert result["step_id"] == "pv_data"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"grid_mode": "split", "battery_mode": "split"}
    )
    assert result["step_id"] == "pv_data_sensors"
    assert [str(key) for key in result["data_schema"].schema] == [
        "grid_import", "grid_export", "pv_power", "battery_charge", "battery_discharge",
    ]

    # A sensor without a value is refused
    _power(hass, "sensor.off", "unavailable")
    sensors = {"grid_import": IMPORT, "grid_export": EXPORT, "pv_power": PV,
               "battery_charge": CHARGE, "battery_discharge": "sensor.off"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], sensors)
    assert result["errors"] == {"battery_discharge": "sensor_no_value"}

    sensors["battery_discharge"] = DISCHARGE
    result = await hass.config_entries.options.async_configure(result["flow_id"], sensors)
    assert result["step_id"] == "pv_data_check"
    assert result["errors"] == {}
    assert result["description_placeholders"] == {
        "grid": "-1200", "pv": "2500", "battery": "300", "house": "1600",
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        "scan_interval": 20, "correction_factor": "1.0", "max_current_limit": 16,
        "pv_data": True, "grid_mode": "split", "battery_mode": "split", **sensors,
    }
    await hass.async_block_till_done()

    # Reloaded: sent at once and every 5 seconds
    assert v2_status["ids"] == {"pGrid": -1200.0, "pPv": 2500.0, "pAkku": 300.0}
    _power(hass, EXPORT, 0)
    _power(hass, IMPORT, 400)
    await _tick(hass)
    assert v2_status["ids"] == {"pGrid": 400.0, "pPv": 2500.0, "pAkku": 300.0}


async def test_options_check_signs(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A negative house consumption shows a hint; submitting again saves."""
    _power(hass, GRID, -1000)
    entry = await _add_with_options(hass, {**SINGLE, "pv_data": False})

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 20, "correction_factor": "1.0", "max_current_limit": "16", "pv_data": True},
    )
    # The earlier settings are suggested
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"grid_mode": "single", "battery_mode": "none"}
    )
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description
    }
    assert suggested == {"grid_power": GRID, "grid_invert": False}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"grid_power": GRID, "grid_invert": False}
    )
    assert result["errors"] == {"base": "check_signs"}
    assert result["description_placeholders"]["house"] == "-1000"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["pv_data"] is True


async def test_options_switch_off(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Switched off: the sensors stay suggested, nothing is sent, sensors removed."""
    _, v2_status = chargers
    _power(hass, GRID, 100)
    _power(hass, PV, 0)
    entry = await _add_with_options(hass, SETTINGS)
    registry = er.async_get(hass)
    assert registry.async_get("sensor.goecharger_new_pv_data_grid")

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 20, "correction_factor": "1.0", "max_current_limit": "16", "pv_data": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {**SETTINGS, "pv_data": False}
    await hass.async_block_till_done()
    assert entry.runtime_data.pv_data_sender is None
    assert registry.async_get("sensor.goecharger_new_pv_data_grid") is None

    del v2_status["ids"]
    await _tick(hass)
    assert "ids" not in v2_status


async def test_options_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """With the API v1 the option is not offered and not stored."""
    entry = await _add(hass, "old", CHARGER_HOST, "auto")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "pv_data" not in [str(key) for key in result["data_schema"].schema]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 20, "correction_factor": "1.0", "max_current_limit": "16"}
    )
    assert "pv_data" not in entry.options


async def test_not_sent_with_api_v1(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Options from the API v2 do nothing after a change to the API v1."""
    _power(hass, GRID, 100)
    entry = await _add_with_options(hass, SETTINGS)
    assert entry.runtime_data.pv_data_sender is not None
    hass.config_entries.async_update_entry(entry, data={**entry.data, "api_version": "v1"})
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.pv_data_sender is None


# --- sending ---


async def test_sender_without_grid_value(
    hass: HomeAssistant, chargers, caplog  # noqa: F811
) -> None:
    """Without the grid value nothing is sent; logged once, and when it works again."""
    _, v2_status = chargers
    caplog.set_level(logging.INFO)
    _power(hass, GRID, "unavailable")
    await _add_with_options(hass, SETTINGS)
    await _tick(hass)
    await _tick(hass)
    assert "ids" not in v2_status
    assert caplog.text.count("the power of the grid is unknown") == 1

    _power(hass, GRID, -300)
    await _tick(hass)
    assert v2_status["ids"] == {"pGrid": -300.0}
    assert "sent again" in caplog.text


async def test_sender_error(hass: HomeAssistant, chargers, caplog) -> None:  # noqa: F811
    """A failed request is logged once; the next one is sent again."""
    _, v2_status = chargers
    _power(hass, GRID, 200)
    entry = await _add_with_options(hass, SETTINGS)
    api = entry.runtime_data.api

    async def fail(*args):
        raise GoeChargerError("timeout")

    original = api._api.async_set_pv_data
    api._api.async_set_pv_data = fail
    await _tick(hass)
    await _tick(hass)
    assert caplog.text.count("sending failed: timeout") == 1
    assert entry.runtime_data.pv_data_sender.last_problem == "send_failed"

    api._api.async_set_pv_data = original
    _power(hass, GRID, 250)
    await _tick(hass)
    assert v2_status["ids"] == {"pGrid": 250.0}
    assert entry.runtime_data.pv_data_sender.last_problem is None


async def test_sender_skips_while_sending(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """A request that is still running is not started twice."""
    _power(hass, GRID, 200)
    entry = await _add_with_options(hass, SETTINGS)
    sender = entry.runtime_data.pv_data_sender
    sender._sending = True
    sender.last_sent = None
    await sender.async_send()
    assert sender.last_sent is None


async def test_stopped_on_unload(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    _, v2_status = chargers
    _power(hass, GRID, 200)
    entry = await _add_with_options(hass, SETTINGS)
    assert await hass.config_entries.async_unload(entry.entry_id)
    del v2_status["ids"]
    await _tick(hass)
    assert "ids" not in v2_status


# --- sensors and diagnostics ---


async def test_sensors(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """The data the charger received; age from rbt - inva."""
    _, v2_status = chargers
    _power(hass, GRID, 200)
    v2_status.update(pgrid=-1500, ppv=2500, pakku=None, dsrc="custom",
                     rbt=84510815, inva=84500815)
    await _add_with_options(hass, SETTINGS)

    grid = hass.states.get("sensor.goecharger_new_pv_data_grid")
    assert float(grid.state) == -1500
    assert grid.attributes["unit_of_measurement"] == "W"
    assert float(hass.states.get("sensor.goecharger_new_pv_data_pv").state) == 2500
    assert hass.states.get("sensor.goecharger_new_pv_data_battery").state == "unknown"
    assert float(hass.states.get("sensor.goecharger_new_pv_data_age").state) == 10


async def test_no_sensors_without_option(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    await _add(hass, "new", V2_HOST, "v2")
    assert hass.states.get("sensor.goecharger_new_pv_data_grid") is None


async def test_diagnostics(hass: HomeAssistant, chargers) -> None:  # noqa: F811
    """Settings and the last data sent; not in last_writes (every 5 s)."""
    _power(hass, GRID, -700)
    _power(hass, PV, 1.1, "kW")
    entry = await _add_with_options(hass, SETTINGS)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    pv_data = diagnostics["pv_data"]
    assert pv_data["settings"]["grid_power"] == GRID
    assert pv_data["last_sent"] == {"grid": -700.0, "pv": 1100.0, "battery": None}
    assert pv_data["last_sent_time"] is not None
    assert pv_data["last_problem"] is None
    assert diagnostics["last_writes"] == []

    entry2 = await _add(hass, "other", V2_HOST, "v2")
    assert (await async_get_config_entry_diagnostics(hass, entry2))["pv_data"] is None


@pytest.mark.parametrize(("api_version", "offered"), [("v2", True), ("auto", False)])
async def test_options_not_loaded(hass: HomeAssistant, api_version, offered) -> None:
    """A charger that is not loaded: offered if the API v2 is set."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="new", data={**MOCK_CONFIG_ENTRY_DATA, "api_version": api_version}
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert ("pv_data" in [str(key) for key in result["data_schema"].schema]) is offered
