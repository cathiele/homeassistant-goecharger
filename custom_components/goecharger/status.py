"""Values of the sensors, read from the status of aiogoecharger.

The sensors keep the states they had with the goecharger library: same
keys, same texts, same units (kW, kWh) and the same rounding. The tests
check this against goecharger for all recorded fixtures
(tests/test_status.py).
"""

from typing import Any

from aiogoecharger import (
    AccessControl,
    Adapter,
    ApiVersion,
    CableLockMode,
    CarState,
    ChargerError,
    ChargerStatus,
    StopMode,
)

CAR_STATUS: dict[CarState | None, str] = {
    CarState.IDLE: "Charger ready, no vehicle",
    CarState.CHARGING: "charging",
    CarState.WAIT_CAR: "Waiting for vehicle",
    CarState.COMPLETE: "charging finished, vehicle still connected",
}
CHARGER_ERROR: dict[ChargerError | None, str] = {
    ChargerError.NONE: "OK",
    ChargerError.RCCB: "RCCB",
    ChargerError.PHASE: "PHASE",
    ChargerError.NO_GROUND: "NO_GROUND",
    ChargerError.INTERNAL: "INTERNAL",
}
ACCESS_CONTROL: dict[AccessControl | None, str] = {
    AccessControl.OPEN: "free",
    AccessControl.RFID_APP: "rfid/app",
    AccessControl.AUTOMATIC: "cost based / automatic",
}
STOP_MODE: dict[StopMode | None, str] = {StopMode.MANUAL: "manual", StopMode.KWH: "kWh based"}
ADAPTER: dict[Adapter | None, str] = {Adapter.NONE: "No Adapter", Adapter.ADAPTER_16A: "16A-Adapter"}
# Value of the cable_lock_mode sensor (ust)
CABLE_LOCK_MODE: dict[CableLockMode | None, int] = {
    CableLockMode.UNLOCK_CAR_FIRST: 0,
    CableLockMode.AUTOMATIC: 1,
    CableLockMode.LOCKED: 2,
}

UNKNOWN = "unknown"
# Text for an error code the integration does not know
UNKNOWN_ERROR = "UNKNOWN"

TOKENS = ("a", "r", "d", "4", "5", "6", "7", "8", "9", "1")


def _on_off(value: bool | None) -> str:
    return UNKNOWN if value is None else "on" if value else "off"


def _text(value: str | None) -> str:
    return UNKNOWN if value is None else value


def _number(value: float, ndigits: int = 3) -> int | float:
    """Return whole numbers as int (234), others rounded (234.36)."""
    if value.is_integer():
        return int(value)
    return round(value, ndigits)


def _decimal(value: float) -> float:
    return round(value, 3)


def _temperatures(status: ChargerStatus) -> tuple[Any, list[float | None]]:
    """Return the charger temperature and the four single temperatures."""
    if status.api_version is ApiVersion.V2:
        # The mean of the sensors that send a value; no 0 for missing sensors
        single = list(status.temperatures[:4]) + [None] * (4 - len(status.temperatures[:4]))
        return status.temperature, [None if t is None else round(t, 2) for t in single]
    if status.temperatures:
        # Sensors that are not sent count as 0 for the mean, as before.
        single = list(status.temperatures[:4]) + [0.0] * (4 - len(status.temperatures[:4]))
        values = [value for value in single if value is not None]
        if all(value is None for value in status.temperatures[:4]):
            return None, single
        return int(sum(values) / len(values)), [
            None if value is None else round(value, 2) for value in single
        ]
    if status.temperature is not None:
        # Old firmwares only send "tmp"
        return int(status.temperature), [None] * 4
    # Firmware 60.x sends no temperature via the API v1
    return None, [None] * 4


def to_sensor_values(status: ChargerStatus) -> dict[str, Any]:
    """Return the values of the sensors for a status of the charger."""
    phases = status.phases
    pre = phases.pre_contactor if phases else (None, None, None)
    post = phases.post_contactor if phases else (None, None, None)
    charger_temp, temps = _temperatures(status)
    m = status.measurements
    cards = status.energy_by_card
    values: dict[str, Any] = {
        "car_status": CAR_STATUS.get(status.car_state, UNKNOWN),
        "charger_max_current": status.current or 0,
        "charger_absolute_max_current": status.absolute_max_current or 0,
        "charger_err": CHARGER_ERROR.get(status.error, UNKNOWN_ERROR),
        "charger_access": ACCESS_CONTROL.get(status.access_control, UNKNOWN),
        "allow_charging": _on_off(status.allow_charging),
        "stop_mode": STOP_MODE.get(status.stop_mode, UNKNOWN),
        "cable_lock_mode": CABLE_LOCK_MODE.get(status.cable_lock_mode, 0),
        "cable_max_current": status.cable_max_current or 0,
        "pre_contactor_l1": _on_off(pre[0]),
        "pre_contactor_l2": _on_off(pre[1]),
        "pre_contactor_l3": _on_off(pre[2]),
        "post_contactor_l1": _on_off(post[0]),
        "post_contactor_l2": _on_off(post[1]),
        "post_contactor_l3": _on_off(post[2]),
        "charger_temp": charger_temp,
        "charger_temp0": temps[0],
        "charger_temp1": temps[1],
        "charger_temp2": temps[2],
        "charger_temp3": temps[3],
        "current_session_charged_energy": status.session_energy or 0.0,
        "charge_limit": status.charge_limit or 0.0,
        "adapter": ADAPTER.get(status.adapter, UNKNOWN),
        "unlocked_by_card": status.unlocked_by_card or 0,
        "energy_total": status.energy_total or 0.0,
        "energy_by_token": {
            f"token_{token}": (cards[index] if index < len(cards) else None) or 0.0
            for index, token in enumerate(TOKENS)
        },
        "wifi": (
            UNKNOWN
            if status.wifi_connected is None
            else "connected"
            if status.wifi_connected
            else "not connected"
        ),
        "firmware": _text(status.firmware),
        "serial_number": _text(status.serial_number),
        "wifi_ssid": _text(status.wifi_ssid),
        "wifi_enabled": _on_off(status.wifi_enabled),
        "timezone_offset": (
            -100 if status.timezone_offset is None else int(status.timezone_offset)
        ),
        "timezone_dst_offset": status.timezone_dst_offset or 0,
    }
    if m is None:
        values.update(
            dict.fromkeys(("u_l1", "u_l2", "u_l3", "u_n", "lf_l1", "lf_l2", "lf_l3", "lf_n"), 0)
        )
        values.update(
            dict.fromkeys(
                ("i_l1", "i_l2", "i_l3", "p_l1", "p_l2", "p_l3", "p_n", "p_all"), 0.0
            )
        )
        return values
    values.update(
        {
            # V
            "u_l1": _number(m.voltage[0]),
            "u_l2": _number(m.voltage[1]),
            "u_l3": _number(m.voltage[2]),
            "u_n": _number(m.voltage_n),
            # A
            "i_l1": _decimal(m.current[0]),
            "i_l2": _decimal(m.current[1]),
            "i_l3": _decimal(m.current[2]),
            # W -> kW
            "p_l1": _decimal(m.power[0] / 1000),
            "p_l2": _decimal(m.power[1] / 1000),
            "p_l3": _decimal(m.power[2] / 1000),
            "p_n": _decimal(m.power_n / 1000),
            "p_all": _decimal(m.power_total / 1000),
            # %
            "lf_l1": _number(m.power_factor[0]),
            "lf_l2": _number(m.power_factor[1]),
            "lf_l3": _number(m.power_factor[2]),
            "lf_n": _number(m.power_factor_n),
        }
    )
    return values
