"""API v1 or v2: each charger uses its own API (setting "api_version")."""

from unittest.mock import MagicMock, patch

import pytest
from aiogoecharger import ApiVersion
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from .ha_test import MockConfigEntry

from custom_components.goecharger.const import DOMAIN

from .conftest import FakeSession, answer, apply_payload, load_status, load_v2_status
from .const import CHARGER_HOST, FIXTURE_IDLE, MOCK_CONFIG_ENTRY_DATA

V2_HOST = "192.168.1.20"
V2_FIXTURE = "v4_fw60.6_charging.json"


@pytest.fixture
def chargers():
    """An old charger with API v1 only and a new one that also has API v2."""
    v1_status = load_status(FIXTURE_IDLE)
    v2_status = load_v2_status(V2_FIXTURE)

    def fake_get(url, *args, **kwargs):
        return answer(apply_payload(v1_status, url))

    mock = MagicMock(side_effect=fake_get)
    with patch(
        "custom_components.goecharger.coordinator.async_get_clientsession",
        return_value=FakeSession(mock, v2={V2_HOST: v2_status}),
    ):
        yield mock, v2_status


async def _add(hass: HomeAssistant, name: str, host: str, api_version: str | None):
    data = {**MOCK_CONFIG_ENTRY_DATA, "name": name, "host": host}
    if api_version is not None:
        data["api_version"] = api_version
    entry = MockConfigEntry(domain=DOMAIN, title=name, data=data, unique_id=name)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_two_chargers_with_different_api(hass: HomeAssistant, chargers) -> None:
    """An old charger uses the API v1, a new one the API v2, at the same time."""
    old = await _add(hass, "old", CHARGER_HOST, "auto")
    new = await _add(hass, "new", V2_HOST, "auto")

    assert old.runtime_data.api.api_version is ApiVersion.V1
    assert new.runtime_data.api.api_version is ApiVersion.V2

    # API v2: current in A, temperatures available
    assert hass.states.get("sensor.goecharger_new_i_l1").state == "5.852"
    assert hass.states.get("sensor.goecharger_new_charger_temp").state == "18.25"
    assert hass.states.get("sensor.goecharger_old_car_status").state == (
        "Charger ready, no vehicle"
    )
    # The stop mode only exists with the API v1
    assert hass.states.get("select.goecharger_old_stop_mode") is not None
    assert hass.states.get("select.goecharger_new_stop_mode") is None


async def test_forced_api_v1(hass: HomeAssistant, chargers) -> None:
    """A charger with API v2 can be used with the API v1."""
    mock, _ = chargers
    entry = await _add(hass, "new", V2_HOST, "v1")

    assert entry.runtime_data.api.api_version is ApiVersion.V1
    assert not any("/api/" in call.args[0] for call in mock.call_args_list)


async def test_existing_entry_keeps_api_v1(hass: HomeAssistant, chargers) -> None:
    """Entries from before the setting keep the API v1 (no change for them)."""
    entry = await _add(hass, "new", V2_HOST, None)

    assert entry.runtime_data.api.api_version is ApiVersion.V1


async def test_forced_api_v2_writes_with_api_v2(hass: HomeAssistant, chargers) -> None:
    """Settings are written with the API of the charger."""
    mock, v2_status = chargers
    await _add(hass, "new", V2_HOST, "v2")

    await hass.services.async_call(
        "number", "set_value",
        {"entity_id": "number.goecharger_new_max_current", "value": 10},
        blocking=True,
    )
    assert f"http://{V2_HOST}/api/set?amp=10" in [c.args[0] for c in mock.call_args_list]
    assert v2_status["amp"] == 10


async def test_stop_mode_select_removed_with_api_v2(hass: HomeAssistant, chargers) -> None:
    """A stop mode select from the API v1 is removed when the API v2 is used."""
    registry = er.async_get(hass)
    registry.async_get_or_create("select", DOMAIN, "new_stop_mode")

    await _add(hass, "new", V2_HOST, "v2")

    assert registry.async_get_entity_id("select", DOMAIN, "new_stop_mode") is None


async def test_config_flow_api_v2_not_supported(hass: HomeAssistant, chargers) -> None:
    """An old charger cannot be added with the API v2."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MOCK_CONFIG_ENTRY_DATA, "api_version": "v2"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"api_version": "api_not_supported"}


async def _fix(hass: HomeAssistant, issue_id: str, step: str) -> None:
    from homeassistant.components.repairs import repairs_flow_manager
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "repairs", {})
    manager = repairs_flow_manager(hass)
    result = await manager.async_init(DOMAIN, data={"issue_id": issue_id})
    assert result["type"] is FlowResultType.MENU
    result = await manager.async_configure(result["flow_id"], {"next_step_id": step})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_repair_existing_entry_with_api_v2(hass: HomeAssistant, chargers) -> None:
    """An entry from before the setting is told that the charger has API v2."""
    from homeassistant.helpers import issue_registry as ir

    entry = await _add(hass, "new", V2_HOST, None)
    await hass.async_block_till_done()
    issue_id = f"api_v2_available_{entry.entry_id}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None and issue.is_fixable

    await _fix(hass, issue_id, "use_auto")

    assert entry.data["api_version"] == "auto"
    assert entry.runtime_data.api.api_version is ApiVersion.V2
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_repair_keep_api_v1(hass: HomeAssistant, chargers) -> None:
    """Keeping the API v1 saves the setting: the issue does not come back."""
    from homeassistant.helpers import issue_registry as ir

    entry = await _add(hass, "new", V2_HOST, None)
    await hass.async_block_till_done()
    issue_id = f"api_v2_available_{entry.entry_id}"

    await _fix(hass, issue_id, "use_v1")

    assert entry.data["api_version"] == "v1"
    assert entry.runtime_data.api.api_version is ApiVersion.V1
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_repair_menu_names_its_step(
    hass: HomeAssistant, chargers, caplog
) -> None:
    """The menu passes its step: Home Assistant 2027.5 refuses one without."""
    entry = await _add(hass, "new", V2_HOST, None)
    await hass.async_block_till_done()

    await _fix(hass, f"api_v2_available_{entry.entry_id}", "use_v1")

    assert "without passing a step_id" not in caplog.text


async def test_no_repair_for_charger_without_api_v2(hass: HomeAssistant, chargers) -> None:
    """An old charger without API v2 gets no issue."""
    from homeassistant.helpers import issue_registry as ir

    entry = await _add(hass, "old", CHARGER_HOST, None)
    await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(
        DOMAIN, f"api_v2_available_{entry.entry_id}"
    ) is None


async def test_repair_forced_api_not_enabled(hass: HomeAssistant, chargers) -> None:
    """The forced API is disabled in the go-e app, the other one answers."""
    from homeassistant.helpers import issue_registry as ir

    mock, _ = chargers
    entry = await _add(hass, "new", V2_HOST, "v1")
    issue_id = f"api_not_available_{entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None

    # API v1 disabled in the go-e app: /status no longer answers
    v1 = mock.side_effect
    mock.side_effect = lambda url, *a, **k: (
        v1(url) if "/api/" in url else (_ for _ in ()).throw(ValueError)
    )
    await entry.runtime_data.async_refresh()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders["other_api"] == "v2"

    await _fix(hass, issue_id, "use_v2")

    assert entry.data["api_version"] == "v2"
    assert entry.runtime_data.api.api_version is ApiVersion.V2
    assert entry.runtime_data.last_update_success
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_repair_gone_when_api_enabled_again(hass: HomeAssistant, chargers) -> None:
    """The issue disappears by itself once the API answers again."""
    from homeassistant.helpers import issue_registry as ir

    mock, _ = chargers
    entry = await _add(hass, "new", V2_HOST, "v1")
    issue_id = f"api_not_available_{entry.entry_id}"
    v1 = mock.side_effect
    mock.side_effect = lambda url, *a, **k: (
        v1(url) if "/api/" in url else (_ for _ in ()).throw(ValueError)
    )
    await entry.runtime_data.async_refresh()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    mock.side_effect = v1
    await entry.runtime_data.async_refresh()

    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.parametrize(
    ("variant", "setting", "api", "expected"),
    [
        # API v2 reports the variant: the setting is not used
        (11, "32", "v2", 16),
        (22, "16", "v2", 32),
        # API v1 does not report it: the setting is used
        (22, "16", "v1", 16),
        (11, "32", "v1", 32),
    ],
)
async def test_highest_current_from_variant(
    hass: HomeAssistant, chargers, variant, setting, api, expected
) -> None:
    """11 kW = 16 A, 22 kW = 32 A from the charger (API v2), else the setting."""
    _, v2_status = chargers
    v2_status["var"] = variant
    v2_status["ama"] = 32
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="new",
        data={**MOCK_CONFIG_ENTRY_DATA, "name": "new", "host": V2_HOST,
              "api_version": api, "max_current_limit": int(setting)},
        unique_id="new",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("number.goecharger_new_absolute_max_current")
    assert state.attributes["max"] == expected


async def test_reconfigure_api_v2_not_supported(hass: HomeAssistant, chargers) -> None:
    """An old charger cannot be reconfigured to the API v2; the form says why."""
    entry = await _add(hass, "old", CHARGER_HOST, "v1")
    result = await entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": CHARGER_HOST, "api_version": "v2"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"api_version": "api_not_supported"}
    assert entry.data["api_version"] == "v1"
