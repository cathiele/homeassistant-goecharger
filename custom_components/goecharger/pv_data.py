"""PV surplus data from Home Assistant sensors for the charger (beta).

The charger's own PV surplus logic (eco mode with PV surplus) needs the
power of the grid, and optionally of the PV and the battery. It gets them
from a go-e Controller, a supported inverter, or (here) with the API key
ids. The charger forgets the data after about 10 seconds: it is sent every
5 seconds.
"""

import logging
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from aiogoecharger import GoeChargerError
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfPower,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import PowerConverter

from .const import (
    CONF_BATTERY_CHARGE,
    CONF_BATTERY_DISCHARGE,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_MODE,
    CONF_BATTERY_POWER,
    CONF_GRID_EXPORT,
    CONF_GRID_IMPORT,
    CONF_GRID_INVERT,
    CONF_GRID_MODE,
    CONF_GRID_POWER,
    CONF_PV_DATA,
    CONF_PV_POWER,
    MODE_NONE,
    MODE_SINGLE,
    MODE_SPLIT,
)

_LOGGER = logging.getLogger(__name__)

SEND_INTERVAL = timedelta(seconds=5)

# Settings of the PV data in the options
PV_DATA_KEYS = (
    CONF_PV_DATA,
    CONF_GRID_MODE,
    CONF_GRID_POWER,
    CONF_GRID_INVERT,
    CONF_GRID_IMPORT,
    CONF_GRID_EXPORT,
    CONF_BATTERY_MODE,
    CONF_BATTERY_POWER,
    CONF_BATTERY_INVERT,
    CONF_BATTERY_CHARGE,
    CONF_BATTERY_DISCHARGE,
    CONF_PV_POWER,
)


@dataclass(frozen=True)
class PvData:
    """Power in W as the charger expects it."""

    grid: float
    """From the grid positive, to the grid negative."""
    pv: float | None
    """PV production."""
    battery: float | None
    """Discharging positive, charging negative."""

    @property
    def house(self) -> float:
        """Power used in the house (with the charger): should not be negative."""
        return self.grid + (self.pv or 0) + (self.battery or 0)


def sensor_problem(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return why a sensor cannot be used, or None."""
    state = hass.states.get(entity_id)
    if state is None:
        return "sensor_not_found"
    if state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) not in PowerConverter.VALID_UNITS:
        return "sensor_not_power"
    if sensor_watts(hass, entity_id) is None:
        return "sensor_no_value"
    return None


def sensor_watts(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """Return the power of a sensor in W, None without a value."""
    if not entity_id or (state := hass.states.get(entity_id)) is None:
        return None
    if state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit not in PowerConverter.VALID_UNITS:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return PowerConverter.convert(value, unit, UnitOfPower.WATT)


def _signed(
    hass: HomeAssistant,
    settings: dict[str, Any],
    mode: str,
    single: str,
    invert: str,
    positive: str,
    negative: str,
) -> float | None:
    """Return a power with a sign from one sensor or two positive sensors."""
    if mode == MODE_SINGLE:
        value = sensor_watts(hass, settings.get(single))
        if value is None:
            return None
        return -value if settings.get(invert) else value
    if mode == MODE_SPLIT:
        plus = sensor_watts(hass, settings.get(positive))
        minus = sensor_watts(hass, settings.get(negative))
        if plus is None or minus is None:
            return None
        # Only one of them is above 0, but both can be for a moment when
        # the sensors are not updated at the same time.
        return plus - minus
    return None


def read_pv_data(hass: HomeAssistant, settings: dict[str, Any]) -> PvData | None:
    """Return the PV data of the sensors; None without the power of the grid."""
    grid = _signed(
        hass,
        settings,
        settings.get(CONF_GRID_MODE, MODE_SINGLE),
        CONF_GRID_POWER,
        CONF_GRID_INVERT,
        CONF_GRID_IMPORT,
        CONF_GRID_EXPORT,
    )
    if grid is None:
        return None
    battery = _signed(
        hass,
        settings,
        settings.get(CONF_BATTERY_MODE, MODE_NONE),
        CONF_BATTERY_POWER,
        CONF_BATTERY_INVERT,
        CONF_BATTERY_DISCHARGE,
        CONF_BATTERY_CHARGE,
    )
    return PvData(grid, sensor_watts(hass, settings.get(CONF_PV_POWER)), battery)


class PvDataSender:
    """Send the PV data to the charger every 5 seconds."""

    def __init__(self, hass: HomeAssistant, name: str, api: Any, settings: dict[str, Any]) -> None:
        """Initialize the sender."""
        self._hass = hass
        self._name = name
        self._api = api
        self.settings = {key: settings[key] for key in PV_DATA_KEYS if key in settings}
        self.last_sent: dict[str, Any] | None = None
        self.last_sent_time: datetime | None = None
        self.last_problem: str | None = None
        self._sending = False

    @callback
    def async_start(self) -> CALLBACK_TYPE:
        """Send now and every 5 seconds; return the function that stops it."""
        self._hass.async_create_background_task(self.async_send(), "goecharger PV data")
        return async_track_time_interval(
            self._hass,
            self._async_send_at,
            SEND_INTERVAL,
            name=f"goecharger PV data {self._name}",
            cancel_on_shutdown=True,
        )

    async def _async_send_at(self, _now: datetime) -> None:
        await self.async_send()

    async def async_send(self) -> None:
        """Send the current PV data, if the power of the grid is known."""
        if self._sending:
            # The last request has not finished yet
            return
        data = read_pv_data(self._hass, self.settings)
        if data is None:
            # The charger stops its PV surplus charging after about 10 s.
            self._problem("no_grid_power", "the power of the grid is unknown, nothing is sent")
            return
        self._sending = True
        try:
            await self._api.async_set_pv_data(data.grid, data.pv, data.battery)
        except GoeChargerError as err:
            self._problem("send_failed", f"sending failed: {err}")
            return
        finally:
            self._sending = False
        if self.last_problem is not None:
            _LOGGER.info("PV data for %s: sent again", self._name)
            self.last_problem = None
        self.last_sent = asdict(data)
        self.last_sent_time = dt_util.utcnow()

    def _problem(self, problem: str, text: str) -> None:
        # Logged once, not every 5 seconds
        if self.last_problem != problem:
            _LOGGER.warning("PV data for %s: %s", self._name, text)
        self.last_problem = problem

    def diagnostics(self) -> dict[str, Any]:
        """Return the settings and the last data sent."""
        return {
            "settings": self.settings,
            "last_sent": self.last_sent,
            "last_sent_time": self.last_sent_time.isoformat() if self.last_sent_time else None,
            "last_problem": self.last_problem,
        }
