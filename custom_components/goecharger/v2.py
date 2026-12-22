"""Values that only the API v2 reports."""

from aiogoecharger import ChargerStatus


def model_name(status: ChargerStatus | None) -> str:
    """Model for the device: e.g. "go-eCharger V4 11 kW"; "HOME" if unknown (API v1)."""
    if status is None or not status.model:
        return "HOME"
    model = status.model.replace("_", " ")
    return f"{model} {status.variant} kW" if status.variant else model
