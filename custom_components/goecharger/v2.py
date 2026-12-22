"""Values that only the API v2 reports."""

from aiogoecharger import ChargerStatus, ForceState, PhaseMode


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


def _option(options: dict, value) -> str | None:
    return next((option for option, item in options.items() if item == value), None)


def v2_values(status: ChargerStatus) -> dict:
    """Return the values of the API v2 for the status of the coordinator."""
    return {
        "phase_mode": _option(PHASE_MODES, status.phase_mode),
        "force_state": _option(FORCE_STATES, status.force_state),
    }
