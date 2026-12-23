"""Values that only the API v2 reports."""

from typing import Any

from aiogoecharger import (
    CableUnlockStatus,
    ChargerStatus,
    ForceState,
    LogicMode,
    PhaseMode,
)


def model_name(status: ChargerStatus | None) -> str:
    """Model for the device: e.g. "go-eCharger V4 11 kW"; "HOME" if unknown (API v1)."""
    if status is None or not status.model:
        return "HOME"
    model = status.model.replace("_", " ")
    return f"{model} {status.variant} kW" if status.variant else model


# Option of the select -> value of the charger
PHASE_MODES = {
    "auto": PhaseMode.AUTO,
    "one": PhaseMode.ONE,
    "three": PhaseMode.THREE,
}
FORCE_STATES = {
    "neutral": ForceState.NEUTRAL,
    "off": ForceState.OFF,
    "on": ForceState.ON,
}
# State of the cable lock; "unknown" is shown as unknown (no option)
CABLE_LOCK_STATES = {
    "unlocked": CableUnlockStatus.UNLOCKED,
    "unlock_failed": CableUnlockStatus.UNLOCK_FAILED,
    "locked": CableUnlockStatus.LOCKED,
    "lock_failed": CableUnlockStatus.LOCK_FAILED,
    "unlocked_power_outage": CableUnlockStatus.UNLOCKED_POWER_OUTAGE,
}
CHARGING_MODES = {
    "default": LogicMode.DEFAULT,
    "eco": LogicMode.ECO,
    "next_trip": LogicMode.NEXT_TRIP,
}

# modelStatus: why the charger charges or not
# (https://github.com/goecharger/go-eCharger-API-v2, API_KEYS_FIRMWARE/apikeys-en.md)
CHARGING_REASONS: dict[int | None, str] = {
    0: "no_charge_ctrl_data",
    1: "overtemperature",
    2: "access_control_wait",
    3: "force_state_on",
    4: "force_state_off",
    5: "scheduler",
    6: "energy_limit",
    7: "awattar_price_low",
    8: "automatic_stop_test_charge",
    9: "automatic_stop_not_enough_time",
    10: "automatic_stop",
    11: "automatic_stop_no_clock",
    12: "pv_surplus",
    13: "fallback_go_e_default",
    14: "fallback_go_e_scheduler",
    15: "fallback_default",
    16: "fallback_go_e_awattar",
    17: "fallback_awattar",
    18: "fallback_automatic_stop",
    19: "car_compatibility_keep_alive",
    20: "charge_pause_not_allowed",
    22: "simulate_unplugging",
    23: "phase_switch",
    24: "min_pause_duration",
    26: "error",
    27: "load_management",
    28: "ocpp",
    29: "reconnect_delay",
    30: "adapter_blocking",
    31: "underfrequency_control",
    32: "unbalanced_load",
    33: "discharging_pv_battery",
    34: "grid_monitoring",
    35: "ocpp_fallback",
    # Firmware 60.4 and newer (apikeys_Firmware_60.4_sorted.md)
    36: "floor_detected",
    37: "ocpp_inoperable",
    38: "undervoltage_control",
    39: "zero_setpoint",
    40: "initializing",
    41: "failsafe_limit",
}


def _option(options: dict[str, Any], value: Any) -> str | None:
    return next((option for option, item in options.items() if item == value), None)


def v2_values(status: ChargerStatus) -> dict[str, Any]:
    """Return the values of the API v2 for the status of the coordinator."""
    return {
        "phase_mode": _option(PHASE_MODES, status.phase_mode),
        "force_state": _option(FORCE_STATES, status.force_state),
        "charging_reason": CHARGING_REASONS.get(status.charging_reason),
        "charging_mode": _option(CHARGING_MODES, status.logic_mode),
        "eco_max_price": status.eco_max_price,
        "use_pv_surplus": status.use_pv_surplus,
        "pv_starting_power": status.pv_starting_power,
        "daily_trip_time": status.daily_trip_time,
        "daily_trip_energy": status.daily_trip_energy,
        "pv_data_grid": status.pv_data_grid,
        "pv_data_pv": status.pv_data_pv,
        "pv_data_battery": status.pv_data_battery,
        "pv_data_age": status.pv_data_age,
        "allowed_current": status.allowed_current,
        "charging_duration": status.charging_duration,
        "power_average": status.power_average,
        "session_energy_solar": status.session_energy_solar,
        "session_energy_grid": status.session_energy_grid,
        "session_energy_battery": status.session_energy_battery,
        "session_energy_other": status.session_energy_other,
        "cable_lock_status": _option(CABLE_LOCK_STATES, status.cable_unlock_status),
        "wifi_signal": status.rssi,
        "grid_frequency": status.grid_frequency,
    }
