"""Repairs: choose the API of a charger."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import API_AUTO, API_V1, API_V2, CONF_API_VERSION, DOMAIN

if TYPE_CHECKING:
    # Only for the type check: Home Assistant 2025.11 has no RepairsFlowResult.
    from homeassistant.components.repairs import RepairsFlowResult


class ApiVersionRepairFlow(RepairsFlow):
    """Save the API of the charger and reload it."""

    def __init__(self, entry_id: str, options: list[str]) -> None:
        """Initialize the flow."""
        self._entry_id = entry_id
        self._options = options

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Ask which API to use."""
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_abort(reason="entry_removed")
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
        placeholders = dict(issue.translation_placeholders or {}) if issue else {}
        return self.async_show_menu(
            menu_options=[f"use_{option}" for option in self._options],
            description_placeholders=placeholders,
        )

    async def _async_use(self, api_version: str) -> RepairsFlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_abort(reason="entry_removed")
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_API_VERSION: api_version}
        )
        self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_create_entry(data={})

    async def async_step_use_auto(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Use the API v2 if the charger has it."""
        return await self._async_use(API_AUTO)

    async def async_step_use_v1(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Use the API v1."""
        return await self._async_use(API_V1)

    async def async_step_use_v2(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Use the API v2."""
        return await self._async_use(API_V2)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Create the flow that fixes an issue."""
    data = data or {}
    if issue_id.startswith("api_v2_available_"):
        # Set up before the API setting: switch or keep the API v1
        return ApiVersionRepairFlow(data["entry_id"], [API_AUTO, API_V1])
    # The chosen API does not answer: switch to the API that answers
    return ApiVersionRepairFlow(data["entry_id"], [data["api_version"]])
