"""Tests for the number and select entities of go-eCharger."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import aiohttp
import pytest

from homeassistant.components.number import ATTR_MAX, ATTR_VALUE, SERVICE_SET_VALUE
from homeassistant.components.select import ATTR_OPTION, ATTR_OPTIONS, SERVICE_SELECT_OPTION
from homeassistant.const import ATTR_ENTITY_ID, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goecharger.const import CONF_MAX_CURRENT_LIMIT, DOMAIN
from custom_components.goecharger.coordinator import async_get_coordinators
from custom_components.goecharger.number import _max_current_limit
from custom_components.goecharger.select import SELECTS

from .conftest import answer, apply_payload, load_status
from .const import CHARGER_HOST, CHARGER_NAME, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA

MAX_CURRENT = f"number.goecharger_{CHARGER_NAME}_max_current"
ABSOLUTE_MAX_CURRENT = f"number.goecharger_{CHARGER_NAME}_absolute_max_current"
CHARGE_LIMIT = f"number.goecharger_{CHARGER_NAME}_charge_limit"
CABLE_LOCK_MODE = f"select.goecharger_{CHARGER_NAME}_cable_lock_mode"
STOP_MODE = f"select.goecharger_{CHARGER_NAME}_stop_mode"


async def _setup(hass: HomeAssistant, **data) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title=CHARGER_NAME, data={**MOCK_CONFIG_ENTRY_DATA, **data}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _payloads(mock_charger) -> list[str]:
    prefix = f"http://{CHARGER_HOST}/mqtt?payload="
    return [
        call.args[0][len(prefix):]
        for call in mock_charger.call_args_list
        if call.args[0].startswith(prefix)
    ]


async def test_states(hass: HomeAssistant, mock_charger) -> None:
    """Test the entities show the settings of the charger."""
    await _setup(hass)

    assert hass.states.get(MAX_CURRENT).state == "6"
    # Limited by the absolute max current of the charger.
    assert hass.states.get(MAX_CURRENT).attributes[ATTR_MAX] == 16
    assert hass.states.get(ABSOLUTE_MAX_CURRENT).state == "16"
    # Entries without the setting allow 32 A, as before.
    assert hass.states.get(ABSOLUTE_MAX_CURRENT).attributes[ATTR_MAX] == 32
    assert hass.states.get(CHARGE_LIMIT).state == "18.0"
    state = hass.states.get(CABLE_LOCK_MODE)
    assert state.state == "unlock_car_first"
    assert state.attributes[ATTR_OPTIONS] == ["unlock_car_first", "automatic", "locked"]


@pytest.mark.parametrize(
    ("entity_id", "category"),
    [
        (MAX_CURRENT, None),
        (CHARGE_LIMIT, None),
        (ABSOLUTE_MAX_CURRENT, EntityCategory.CONFIG),
        (CABLE_LOCK_MODE, EntityCategory.CONFIG),
        (STOP_MODE, None),
    ],
)
async def test_entity_category(
    hass: HomeAssistant, mock_charger, entity_id: str, category
) -> None:
    """Test rarely changed settings are configuration entities."""
    await _setup(hass)

    entity = er.async_get(hass).async_get(entity_id)
    assert entity.entity_category == category
    assert entity.unique_id == f"{CHARGER_NAME}_{entity_id.split('_', 2)[2]}"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ({"charger_absolute_max_current": 16, "cable_max_current": 20}, 16),
        ({"charger_absolute_max_current": 32, "cable_max_current": 20}, 20),
        ({"charger_absolute_max_current": 32, "cable_max_current": 13}, 13),
        ({"charger_absolute_max_current": 32, "cable_max_current": 0}, 32),
        ({"charger_absolute_max_current": 32, "adapter": "16A-Adapter"}, 16),
        ({"charger_absolute_max_current": 32, "adapter": "No Adapter"}, 32),
        ({"charger_absolute_max_current": 0}, 32),
        ({"charger_absolute_max_current": 4}, 6),
    ],
)
def test_max_current_limit(status: dict, expected: int) -> None:
    """Test the max current is limited by the settings, cable and adapter."""
    assert _max_current_limit(status) == expected


@pytest.mark.parametrize(("limit", "expected"), [(None, 32), (32, 32), (16, 16)])
async def test_max_current_limit_setting(
    hass: HomeAssistant, mock_charger, limit: int | None, expected: int
) -> None:
    """Test the highest current of the charger set in the config entry."""
    status = {**load_status(FIXTURE_IDLE), "ama": 32, "cbl": 0}

    def fake_get(url, *args, **kwargs):
        response = MagicMock()
        response.json.return_value = status
        return response

    mock_charger.side_effect = fake_get
    await _setup(hass, **({} if limit is None else {CONF_MAX_CURRENT_LIMIT: limit}))

    assert hass.states.get(ABSOLUTE_MAX_CURRENT).attributes[ATTR_MAX] == expected
    assert hass.states.get(MAX_CURRENT).attributes[ATTR_MAX] == expected


@pytest.mark.parametrize(
    ("entity_id", "value", "payload"),
    [
        (MAX_CURRENT, 10, "amx=10"),
        (ABSOLUTE_MAX_CURRENT, 12, "ama=12"),
        (ABSOLUTE_MAX_CURRENT, 32, "ama=32"),
        (CHARGE_LIMIT, 2.5, "dwo=25"),
        (CHARGE_LIMIT, 0, "dwo=0"),
        # Rounded to 0.1 kWh (goecharger cut off: 2.2 kWh)
        (CHARGE_LIMIT, 2.2999999999999998, "dwo=23"),
    ],
)
async def test_set_number(
    hass: HomeAssistant, mock_charger, entity_id: str, value, payload: str
) -> None:
    """Test changing a number writes the setting to the charger."""
    await _setup(hass)

    await hass.services.async_call(
        "number", SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value}, blocking=True,
    )

    assert payload in _payloads(mock_charger)


@pytest.mark.parametrize(
    ("entity_id", "value"),
    [(ABSOLUTE_MAX_CURRENT, 20), (MAX_CURRENT, 17)],
)
async def test_set_number_above_charger_limit(
    hass: HomeAssistant, mock_charger, entity_id: str, value: int
) -> None:
    """Test a 16 A charger rejects currents it does not support."""
    await _setup(hass, **{CONF_MAX_CURRENT_LIMIT: 16})

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "number", SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: entity_id, ATTR_VALUE: value}, blocking=True,
        )

    assert not any(p.startswith(("ama=", "amx=")) for p in _payloads(mock_charger))


@pytest.mark.parametrize(
    ("option", "payload"),
    [("unlock_car_first", "ust=0"), ("automatic", "ust=1"), ("locked", "ust=2")],
)
async def test_select_cable_lock_mode(
    hass: HomeAssistant, mock_charger, option: str, payload: str
) -> None:
    """Test selecting a cable lock mode writes it to the charger."""
    await _setup(hass)

    await hass.services.async_call(
        "select", SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: CABLE_LOCK_MODE, ATTR_OPTION: option}, blocking=True,
    )

    assert payload in _payloads(mock_charger)


@pytest.mark.parametrize(
    ("option", "payload"), [("manual", "stp=0"), ("kwh_based", "stp=2")]
)
async def test_select_stop_mode(
    hass: HomeAssistant, mock_charger, option: str, payload: str
) -> None:
    """Test selecting a stop mode writes it to the charger."""
    await _setup(hass)

    state = hass.states.get(STOP_MODE)
    assert state.state == "manual"
    assert state.attributes[ATTR_OPTIONS] == ["manual", "kwh_based"]

    await hass.services.async_call(
        "select", SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: STOP_MODE, ATTR_OPTION: option}, blocking=True,
    )

    assert payload in _payloads(mock_charger)


@pytest.mark.parametrize(
    ("status", "entity_id", "expected"),
    [
        ({"ust": 2}, CABLE_LOCK_MODE, "locked"),
        ({"stp": 2}, STOP_MODE, "kwh_based"),
        # Not a known stop mode of API v1
        ({"stp": 1}, STOP_MODE, "unknown"),
    ],
)
async def test_select_state_from_charger(
    hass: HomeAssistant, mock_charger, status: dict, entity_id: str, expected: str
) -> None:
    """Test the selects show the setting reported by the charger."""
    status = {**load_status(FIXTURE_IDLE), **{k: str(v) for k, v in status.items()}}

    def fake_get(url, *args, **kwargs):
        response = MagicMock()
        response.json.return_value = status
        return response

    mock_charger.side_effect = fake_get
    await _setup(hass)

    assert hass.states.get(entity_id).state == expected


async def test_set_charger_unreachable(hass: HomeAssistant, mock_charger) -> None:
    """Test a connection error is reported to the caller."""
    await _setup(hass)
    mock_charger.side_effect = aiohttp.ClientConnectionError

    with pytest.raises(HomeAssistantError, match=f'"{CHARGER_NAME}"') as err:
        await hass.services.async_call(
            "number", SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: MAX_CURRENT, ATTR_VALUE: 10}, blocking=True,
        )
    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == "update_failed"


async def test_yaml_charger(hass: HomeAssistant, mock_charger) -> None:
    """Test chargers from configuration.yaml get the entities too."""
    assert await async_setup_component(
        hass,
        DOMAIN,
        {DOMAIN: {"chargers": [[{"name": CHARGER_NAME, "host": CHARGER_HOST}]]}},
    )
    await hass.async_block_till_done()

    for entity_id in (
        MAX_CURRENT, ABSOLUTE_MAX_CURRENT, CHARGE_LIMIT, CABLE_LOCK_MODE, STOP_MODE
    ):
        assert hass.states.get(entity_id) is not None, entity_id

    await hass.services.async_call(
        "number", SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: MAX_CURRENT, ATTR_VALUE: 12}, blocking=True,
    )
    assert "amx=12" in _payloads(mock_charger)

    # Home Assistant shuts YAML coordinators down when it stops.
    for coordinator in async_get_coordinators(hass).values():
        await coordinator.async_shutdown()


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("description", SELECTS, ids=lambda d: d.key)
def test_select_translations(language: str, description) -> None:
    """Test every option of the selects has a text."""
    path = (
        Path(__file__).parent.parent
        / "custom_components" / "goecharger" / "translations" / f"{language}.json"
    )
    states = json.loads(path.read_text(encoding="utf-8"))["entity"]["select"][
        description.translation_key
    ]["state"]
    assert set(states) == set(description.options)
    assert set(description.values) == set(description.states) == set(states)


async def test_max_current_firmware_042(hass: HomeAssistant, mock_charger) -> None:
    """Test the max current shows the current set, also if amp stays (#84).

    Firmware 042 (hardware v2) only changes amx, not amp, when the
    integration sets the current; values from the diagnostics in #84.
    """
    status = {**load_status(FIXTURE_IDLE), "amp": "16", "amx": "16", "ama": "16"}
    mock_charger.side_effect = lambda url, *args, **kwargs: answer(apply_payload(status, url))
    await _setup(hass)
    assert hass.states.get(MAX_CURRENT).state == "16"

    await hass.services.async_call(
        "number",
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: MAX_CURRENT, ATTR_VALUE: 10},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert status["amp"] == "16"
    assert hass.states.get(MAX_CURRENT).state == "10"
