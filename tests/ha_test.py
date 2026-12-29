"""Test helpers of Home Assistant, from the package of the installed version.

Since Home Assistant 2026.11 they come from pytest-homeassistant; the lowest
supported version only has pytest-homeassistant-custom-component.
"""

try:
    from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
    from pytest_homeassistant.components.diagnostics import (
        get_diagnostics_for_config_entry,
    )
except ImportError:
    from pytest_homeassistant_custom_component.common import (  # type: ignore[no-redef]
        MockConfigEntry,
        async_fire_time_changed,
    )
    from pytest_homeassistant_custom_component.components.diagnostics import (  # type: ignore[no-redef]
        get_diagnostics_for_config_entry,
    )

__all__ = [
    "MockConfigEntry",
    "async_fire_time_changed",
    "get_diagnostics_for_config_entry",
]
