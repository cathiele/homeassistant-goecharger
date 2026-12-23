"""End-to-end scenarios, driven like the UI (REST and WebSocket API).

Two simulated chargers:
- go-e-apiv1: 127.0.0.1:8701, API v1 only (old charger)
- go-e-apiv2: 127.0.0.1:8702, API v1 and v2

Usage: python scenarios.py STEP   (run.sh runs the steps in order and
restarts Home Assistant between some of them)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from ha import HA, check, run, sim, token

APIV1 = {"name": "go-e-apiv1", "port": 8701, "p": "goecharger_go_e_apiv1"}
APIV2 = {"name": "go-e-apiv2", "port": 8702, "p": "goecharger_go_e_apiv2"}
SETTINGS = {"scan_interval": 10, "correction_factor": "1.0", "max_current_limit": "16"}
PRIVATE = ["SIM-SSID", "Simulated-Garage", "Card-Alice", "10.9.8.7", "SIMTOKEN", "98701", "98702"]
FINISHED = "charging finished, vehicle still connected"
SNAPSHOT = Path(os.environ.get("WORK", "/tmp")) / "e2e-snapshot.json"


def title(text):
    print(f"\n== {text} ==", flush=True)


# --- helpers -------------------------------------------------------------

async def add(ha, charger, api):
    _, r = await ha.post("/api/config/config_entries/flow", {"handler": "goecharger"})
    _, r = await ha.post(f"/api/config/config_entries/flow/{r['flow_id']}", {
        **SETTINGS, "host": f"127.0.0.1:{charger['port']}", "name": charger["name"],
        "api_version": api})
    return r


async def reconfigure(ha, entry_id, **changes):
    _, r = await ha.post("/api/config/config_entries/flow",
                         {"handler": "goecharger", "entry_id": entry_id})
    # the form shows the current values as suggested values
    current = {f["name"]: (f.get("description") or {}).get("suggested_value", f.get("default"))
               for f in r["data_schema"]}
    _, result = await ha.post(f"/api/config/config_entries/flow/{r['flow_id']}",
                              {**{k: v for k, v in current.items() if v is not None}, **changes})
    return current, result


async def options(ha, entry_id, **changes):
    """Change the options (poll interval, correction factor, highest current)."""
    _, r = await ha.post("/api/config/config_entries/options/flow", {"handler": entry_id})
    current = {f["name"]: (f.get("description") or {}).get("suggested_value", f.get("default"))
               for f in r["data_schema"]}
    _, result = await ha.post(f"/api/config/config_entries/options/flow/{r['flow_id']}",
                              {**{k: v for k, v in current.items() if v is not None}, **changes})
    return current, result


async def fix(ha, issue_id, step):
    _, r = await ha.post("/api/repairs/issues/fix", {"handler": "goecharger", "issue_id": issue_id})
    if r.get("type") != "menu":
        return r
    options = r["menu_options"]
    _, r = await ha.post(f"/api/repairs/issues/fix/{r['flow_id']}", {"next_step_id": step})
    r["_menu"] = options
    return r


async def entry(ha, charger):
    return (await ha.entries()).get(charger["name"])


async def diagnostics(ha, entry_id):
    status, d = await ha.get(f"/api/diagnostics/config_entry/{entry_id}")
    return d.get("data", {}) if status == 200 else {"_status": status}


async def api_of(ha, charger):
    e = await entry(ha, charger)
    return (await diagnostics(ha, e["entry_id"])).get("api_version") if e else None


async def wait_api(ha, charger, api, timeout=40):
    async def ok():
        return await api_of(ha, charger) == api
    return await ha.wait(ok, timeout, what=f"{charger['name']} API {api}")


async def wait_loaded(ha, charger, timeout=40):
    async def ok():
        e = await entry(ha, charger)
        return e is not None and e["state"] == "loaded"
    return await ha.wait(ok, timeout, what=f"{charger['name']} loaded")


async def wait_value(ha, entity, expected, timeout=30, refresh=True):
    async def ok():
        return await ha.value(entity) == expected
    return await ha.wait(ok, timeout, 0.5, what=f"{entity} = {expected}", refresh=refresh)


async def wait_num(ha, entity, expected, timeout=30):
    async def ok():
        return await num(ha, entity) == expected
    return await ha.wait(ok, timeout, 0.5, what=f"{entity} = {expected}")


async def num(ha, entity):
    try:
        return float(await ha.value(entity))
    except (TypeError, ValueError):
        return None


async def entities_of(ha, entry_id):
    items = await ha.call({"type": "config/entity_registry/list"})
    return sorted(e["entity_id"] for e in items if e["config_entry_id"] == entry_id)


async def devices_of(ha, entry_id):
    items = await ha.call({"type": "config/device_registry/list"})
    return [d["id"] for d in items if entry_id in d["config_entries"]]


async def status_of(ha, charger):
    """Values of all sensors, also those disabled by default (diagnostics)."""
    e = await entry(ha, charger)
    return (await diagnostics(ha, e["entry_id"])).get("status", {})


async def refresh(ha, charger):
    await ha.refresh()


async def setv(ha, entity, value):
    domain = entity.split(".")[0]
    if domain == "number":
        return (await ha.service("number", "set_value", {"entity_id": entity, "value": value}))[0]
    if domain == "select":
        return (await ha.service("select", "select_option", {"entity_id": entity, "option": value}))[0]
    if domain == "time":
        return (await ha.service("time", "set_value", {"entity_id": entity, "time": value}))[0]
    return (await ha.service("switch", f"turn_{value}", {"entity_id": entity}))[0]


def near(a, b, tolerance):
    return a is not None and b is not None and abs(a - b) <= tolerance


async def remove(ha, charger):
    e = await entry(ha, charger)
    entry_id = e["entry_id"]
    await ha.s.delete(f"http://127.0.0.1:8123/api/config/config_entries/entry/{entry_id}",
                      headers=ha.h)
    await asyncio.sleep(1)
    check(await entry(ha, charger) is None, f"{charger['name']}: removed")
    check(await entities_of(ha, entry_id) == [], f"{charger['name']}: entities removed")
    check(await devices_of(ha, entry_id) == [], f"{charger['name']}: device removed")
    check(await ha.value(f"sensor.{charger['p']}_car_status") is None, f"{charger['name']}: no state")
    check(not [i for i in await ha.issues() if entry_id in i], f"{charger['name']}: no repair left")
    return entry_id


# Entities of the API v2, per feature
V2_ENTITIES = {
    "restart": "button.{p}_restart",
    "phase_mode": "select.{p}_phase_mode",
    "force_state": "select.{p}_force_state",
    "charging_reason": "sensor.{p}_charging_reason",
    "charging_mode": "select.{p}_charging_mode",
    "eco_max_price": "number.{p}_eco_max_price",
    "use_pv_surplus": "switch.{p}_use_pv_surplus",
    "pv_starting_power": "number.{p}_pv_starting_power",
    "daily_trip_time": "time.{p}_daily_trip_time",
    "daily_trip_energy": "number.{p}_daily_trip_energy",
    "allowed_current": "sensor.{p}_allowed_current",
    "charging_duration": "sensor.{p}_charging_duration",
    "power_average": "sensor.{p}_power_average",
    "session_energy_solar": "sensor.{p}_session_energy_solar",
    "session_energy_grid": "sensor.{p}_session_energy_grid",
    "session_energy_battery": "sensor.{p}_session_energy_battery",
    "session_energy_other": "sensor.{p}_session_energy_other",
    "cable_lock_status": "sensor.{p}_cable_lock_status",
    "wifi_signal": "sensor.{p}_wifi_signal",
    "grid_frequency": "sensor.{p}_grid_frequency",
}


def v2_entities(charger):
    return [entity.format(p=charger["p"]) for entity in V2_ENTITIES.values()]


async def model_of(ha, charger):
    e = await entry(ha, charger)
    items = await ha.call({"type": "config/device_registry/list"})
    return next((d["model"] for d in items if e["entry_id"] in d["config_entries"]), None)


async def sim_state(s, port):
    async with s.get(f"http://127.0.0.1:{port}/sim/state") as r:
        return await r.json()


async def v2_features(ha, s):
    """Only with the API v2."""
    await sim(s, APIV2["port"], plug=1, phases=3, psm=0)
    await setv(ha, f"number.{APIV2['p']}_max_current", 6)
    await v2_force_charging(ha, s)
    await v2_charging_reason(ha, s)
    await v2_charging_mode(ha, s)
    await v2_eco_max_price(ha, s)
    await v2_pv_surplus(ha, s)
    await v2_daily_trip(ha, s)
    await v2_charging_details(ha, s)
    await v2_energy_by_source(ha, s)
    await v2_cable_lock_status(ha, s)
    await v2_wifi_signal_grid_frequency(ha, s)
    await v2_phase_switching(ha, s)
    await v2_model_restart(ha, s)


async def v2_force_charging(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    force = f"select.{p}_force_state"
    title("API v2: force charging")
    check(await wait_value(ha, force, "neutral"), "force charging: neutral")
    check(await setv(ha, force, "off") == 200, "force charging off")
    check((await sim_state(s, port))["frc"] == 1, "charger: frc 1")
    check(await ha.value(force) == "off", "shown at once")
    check(await wait_num(ha, f"sensor.{p}_i_l1", 0), "not charging (no current)")
    check(await ha.value(f"switch.{p}_allow_charging") == "off", "switch allow charging: off")
    check(await setv(ha, force, "on") == 200, "force charging on")
    check((await sim_state(s, port))["frc"] == 2, "charger: frc 2")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"), "charging")
    check(await setv(ha, f"switch.{p}_allow_charging", "off") == 200, "switch off")
    check(await wait_value(ha, force, "off"), "switch off -> force charging off")
    check(await setv(ha, f"switch.{p}_allow_charging", "on") == 200, "switch on")
    check(await wait_value(ha, force, "neutral"), "switch on -> force charging neutral")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"), "charging again")
    check(await setv(ha, force, "maybe") != 200, "unknown option refused")


async def v2_charging_reason(ha, s):
    p = APIV2["p"]
    reason = f"sensor.{p}_charging_reason"
    title("API v2: charging reason")
    check(await wait_value(ha, reason, "fallback_default"), "reason: default")
    await setv(ha, f"switch.{p}_allow_charging", "off")
    check(await wait_value(ha, reason, "force_state_off"), "switch off: reason forced off")
    await setv(ha, f"switch.{p}_allow_charging", "on")
    check(await wait_value(ha, reason, "fallback_default"), "switch on: reason default")
    state = await ha.state(reason)
    check(len(state["attributes"]["options"]) == 40, "40 reasons")


async def v2_charging_mode(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    mode = f"select.{p}_charging_mode"
    title("API v2: charging mode")
    check(await wait_value(ha, mode, "default"), "charging mode: default")
    for option, value in (("eco", 4), ("next_trip", 5), ("default", 3)):
        check(await setv(ha, mode, option) == 200, f"charging mode {option}")
        check((await sim_state(s, port))["lmo"] == value, f"charger: lmo {value}")
        check(await ha.value(mode) == option, "shown at once")
    check(await setv(ha, mode, "turbo") != 200, "unknown option refused")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"), "still charging")


async def v2_eco_max_price(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    price = f"number.{p}_eco_max_price"
    title("API v2: highest price of the eco mode")
    check(await wait_num(ha, price, 3), "eco price: 3 ct/kWh")
    for value in (12.5, -1.5):
        check(await setv(ha, price, value) == 200, f"eco price {value}")
        check((await sim_state(s, port))["awp"] == value, f"charger: awp {value}")
        check(await num(ha, price) == value, "shown at once")
    check(await setv(ha, price, 500) != 200, "500 ct/kWh refused")
    check((await sim_state(s, port))["awp"] == -1.5, "charger: unchanged")
    await setv(ha, price, 3)


async def v2_pv_surplus(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    use, start = f"switch.{p}_use_pv_surplus", f"number.{p}_pv_starting_power"
    title("API v2: PV surplus")
    check(await wait_value(ha, use, "off"), "use PV surplus: off")
    check(await setv(ha, use, "on") == 200, "use PV surplus on")
    check((await sim_state(s, port))["fup"] is True, "charger: fup true")
    check(await ha.value(use) == "on", "shown at once")
    check(await setv(ha, use, "off") == 200, "use PV surplus off")
    check((await sim_state(s, port))["fup"] is False, "charger: fup false")
    check(await num(ha, start) == 1400, "starting power: 1400 W")
    check(await setv(ha, start, 2300) == 200, "starting power 2300 W")
    check((await sim_state(s, port))["fst"] == 2300, "charger: fst 2300")
    check(await num(ha, start) == 2300, "shown at once")
    check(await setv(ha, start, -5) != 200, "negative power refused")
    await setv(ha, start, 1400)


async def v2_daily_trip(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    departure, energy = f"time.{p}_daily_trip_time", f"number.{p}_daily_trip_energy"
    title("API v2: Daily Trip")
    check(await wait_value(ha, departure, "06:00:00"), "departure: 06:00")
    check(await setv(ha, departure, "07:45:00") == 200, "departure 07:45")
    check((await sim_state(s, port))["att"] == 27900, "charger: att 27900")
    check(await ha.value(departure) == "07:45:00", "shown at once")
    check(await setv(ha, departure, "25:00") != 200, "25:00 refused")
    check(await num(ha, energy) == 18, "energy: 18 kWh")
    check(await setv(ha, energy, 25.5) == 200, "energy 25.5 kWh")
    check((await sim_state(s, port))["ate"] == 25500, "charger: ate 25500")
    check(await num(ha, energy) == 25.5, "shown at once")
    check(await setv(ha, energy, 500) != 200, "500 kWh refused")
    check((await sim_state(s, port))["ate"] == 25500, "charger: unchanged")
    await setv(ha, departure, "06:00:00")
    await setv(ha, energy, 18)


async def v2_charging_details(ha, s):
    p = APIV2["p"]
    title("API v2: allowed current, charging duration, average power")
    await refresh(ha, APIV2)
    check(await num(ha, f"sensor.{p}_allowed_current") == 6, "allowed current 6 A")
    check(near(await num(ha, f"sensor.{p}_power_average"), 3 * 230 * 6 * 0.95, 1),
          "average power = power of 3 phases in W")
    first = await num(ha, f"sensor.{p}_charging_duration")
    await asyncio.sleep(1)
    await refresh(ha, APIV2)
    later = await num(ha, f"sensor.{p}_charging_duration")
    check(first is not None and later > first, f"charging duration goes up ({first} -> {later})")
    await setv(ha, f"switch.{p}_allow_charging", "off")
    check(await wait_value(ha, f"sensor.{p}_allowed_current", "unknown"), "not charging: no allowed current")
    check(await wait_num(ha, f"sensor.{p}_power_average", 0), "not charging: 0 W")
    stopped = await num(ha, f"sensor.{p}_charging_duration")
    await asyncio.sleep(1)
    await refresh(ha, APIV2)
    check(await num(ha, f"sensor.{p}_charging_duration") == stopped, "duration of the last charging kept")
    await setv(ha, f"switch.{p}_allow_charging", "on")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"), "charging again")


async def v2_energy_by_source(ha, s):
    p = APIV2["p"]
    title("API v2: energy of the session by source")
    await refresh(ha, APIV2)
    session = await num(ha, f"sensor.{p}_current_session_charged_energy")
    other = await num(ha, f"sensor.{p}_session_energy_other")
    check(near(other, session, 0.05), f"no PV data: other = energy of the session ({other}, {session})")
    for source in ("solar", "grid", "battery"):
        check(await num(ha, f"sensor.{p}_session_energy_{source}") == 0, f"{source}: 0 kWh")
    state = await ha.state(f"sensor.{p}_session_energy_other")
    check(state["attributes"].get("state_class") == "total_increasing", "state class total increasing")


async def v2_cable_lock_status(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    lock = f"sensor.{p}_cable_lock_status"
    title("API v2: state of the cable lock")
    check(await wait_value(ha, lock, "locked"), "car connected: locked")
    await sim(s, port, plug=0)
    check(await wait_value(ha, lock, "unlocked"), "car unplugged: unlocked")
    await sim(s, port, plug=1)
    check(await wait_value(ha, lock, "locked"), "car plugged in: locked")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"), "charging again")


async def v2_wifi_signal_grid_frequency(ha, s):
    p = APIV2["p"]
    title("API v2: Wi-Fi signal and grid frequency (diagnostic, disabled)")
    for key in ("wifi_signal", "grid_frequency"):
        entry_ = await ha.registry(f"sensor.{p}_{key}")
        check(entry_ is not None and entry_.get("disabled_by") == "integration"
              and entry_.get("entity_category") == "diagnostic", f"{key}: diagnostic, disabled")


async def v2_phase_switching(ha, s):
    port, p = APIV2["port"], APIV2["p"]
    phase = f"select.{p}_phase_mode"
    title("API v2: phase switching")
    check(await ha.value(phase) == "auto", "phase switching: automatic")
    check(await setv(ha, phase, "one") == 200, "1 phase")
    st = await sim_state(s, port)
    check(st["psm"] == 1 and st["active_phases"] == 1, f"charger: psm {st['psm']}, {st['active_phases']} phase")
    check(await ha.value(phase) == "one", "shown at once")
    check(await wait_num(ha, f"sensor.{p}_i_l2", 0), "L2 without current")
    check(await num(ha, f"sensor.{p}_i_l1") == 6, "L1 6 A")
    check(near(await num(ha, f"sensor.{p}_p_all"), 230 * 6 * 0.95 / 1000, 0.02), "power of 1 phase")
    check(await setv(ha, phase, "three") == 200, "3 phases")
    check((await sim_state(s, port))["psm"] == 2, "charger: psm 2")
    check(await wait_num(ha, f"sensor.{p}_i_l2", 6), "L2 6 A")
    check(near(await num(ha, f"sensor.{p}_p_all"), 3 * 230 * 6 * 0.95 / 1000, 0.05), "power of 3 phases")
    await sim(s, port, phases=1)
    check(await wait_num(ha, f"sensor.{p}_i_l2", 6, 15), "forced 3 phases: car on 1 phase ignored")
    check(await setv(ha, phase, "auto") == 200, "automatic")
    check(await wait_num(ha, f"sensor.{p}_i_l2", 0), "automatic: follows the charger (1 phase)")
    await sim(s, port, phases=3)
    check(await wait_num(ha, f"sensor.{p}_i_l2", 6), "automatic: 3 phases")


async def v2_model_restart(ha, s):
    c, port, p = APIV2, APIV2["port"], APIV2["p"]
    title("API v2: device model")
    check(await model_of(ha, c) == "go-eCharger V4 11 kW", f"model {await model_of(ha, c)}")

    title("API v2: restart")
    restarts = (await sim_state(s, port))["restarts"]
    status, _ = await ha.service("button", "press", {"entity_id": f"button.{p}_restart"})
    check(status == 200, "restart pressed")
    check((await sim_state(s, port))["restarts"] == restarts + 1, "charger restarted (rst)")
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging", 60), "back after the restart")
    e = await entry(ha, c)
    check(not [i for i in await ha.issues() if e["entry_id"] in i], "no repair after the restart")
    check(await api_of(ha, c) == "v2", "still API v2")


# --- charging: the same for both APIs ------------------------------------


async def charging(ha, s, charger, api):
    """Charging, currents, phases, on/off, cable lock, charge limit, actions."""
    p, port, name = charger["p"], charger["port"], charger["name"]
    tag = f"{name} via API {api}"
    await sim(s, port, plug=1, phases=3, reject="")
    await setv(ha, f"switch.{p}_allow_charging", "on")
    await setv(ha, f"number.{p}_charge_limit", 0)
    if api == "v1":
        await setv(ha, f"select.{p}_stop_mode", "manual")
    await setv(ha, f"number.{p}_max_current", 6)
    await refresh(ha, charger)

    title(f"{tag}: charging on 3 phases")
    check(await ha.value(f"sensor.{p}_car_status") == "charging", f"{tag}: car status charging")
    status = await status_of(ha, charger)
    for n in (1, 2, 3):
        check(await num(ha, f"sensor.{p}_i_l{n}") == 6, f"{tag}: current L{n} 6 A")
        check(status.get(f"post_contactor_l{n}") == "on", f"{tag}: phase L{n} on")
    check(near(await num(ha, f"sensor.{p}_p_all"), 3 * 230 * 6 * 0.95 / 1000, 0.02),
          f"{tag}: power {await ha.value(f'sensor.{p}_p_all')} kW (3 x 230 V x 6 A x 0.95)")
    check(await num(ha, f"sensor.{p}_u_l1") == 230, f"{tag}: voltage 230 V")

    title(f"{tag}: max current 6 A -> 10 A -> 16 A")
    for amps in (10, 16):
        check(await setv(ha, f"number.{p}_max_current", amps) == 200, f"{tag}: set {amps} A")
        check((await sim(s, port))["amp"] == amps, f"{tag}: charger amp {amps}")
        check(await num(ha, f"sensor.{p}_charger_max_current") == amps, f"{tag}: sensor {amps} A")
        check(await num(ha, f"number.{p}_max_current") == amps, f"{tag}: number {amps} A")
        check(await num(ha, f"sensor.{p}_i_l1") == amps, f"{tag}: car draws {amps} A")
        check(near(await num(ha, f"sensor.{p}_p_all"), 3 * 230 * amps * 0.95 / 1000, 0.02),
              f"{tag}: power {await ha.value(f'sensor.{p}_p_all')} kW at {amps} A")
    state = await ha.state(f"number.{p}_max_current")
    check(state["attributes"]["max"] == 16, f"{tag}: max current at most 16 A (16 A charger)")
    check(await setv(ha, f"number.{p}_max_current", 17) != 200, f"{tag}: 17 A refused")
    check((await sim(s, port))["amp"] == 16, f"{tag}: charger keeps 16 A")

    title(f"{tag}: absolute max current limits the max current")
    check(await setv(ha, f"number.{p}_absolute_max_current", 10) == 200, f"{tag}: absolute max 10 A")
    check((await sim(s, port))["ama"] == 10, f"{tag}: charger ama 10")
    state = await ha.state(f"number.{p}_max_current")
    check(state["attributes"]["max"] == 10, f"{tag}: max current now at most 10 A")
    check(await setv(ha, f"number.{p}_max_current", 12) != 200, f"{tag}: 12 A refused")
    check(await setv(ha, f"number.{p}_absolute_max_current", 16) == 200, f"{tag}: absolute max 16 A")
    await setv(ha, f"number.{p}_max_current", 6)

    title(f"{tag}: charging on 1 phase")
    await sim(s, port, phases=1)
    await wait_num(ha, f"sensor.{p}_i_l2", 0)
    check(await num(ha, f"sensor.{p}_i_l1") == 6, f"{tag}: L1 6 A")
    check(await num(ha, f"sensor.{p}_i_l2") == 0 and await num(ha, f"sensor.{p}_i_l3") == 0,
          f"{tag}: L2, L3 0 A")
    status = await status_of(ha, charger)
    check(status.get("post_contactor_l1") == "on" and status.get("post_contactor_l2") == "off",
          f"{tag}: phase L1 on, L2 off")
    check(near(await num(ha, f"sensor.{p}_p_all"), 230 * 6 * 0.95 / 1000, 0.02),
          f"{tag}: power {await ha.value(f'sensor.{p}_p_all')} kW (1 phase)")
    await sim(s, port, phases=3)
    await wait_num(ha, f"sensor.{p}_i_l2", 6)

    title(f"{tag}: allow charging off / on")
    await setv(ha, f"switch.{p}_allow_charging", "off")
    check(await ha.value(f"switch.{p}_allow_charging") == "off", f"{tag}: switch off at once")
    check(await ha.value(f"sensor.{p}_car_status") != "charging", f"{tag}: not charging")
    check(await num(ha, f"sensor.{p}_p_all") == 0, f"{tag}: power 0")
    await setv(ha, f"switch.{p}_allow_charging", "on")
    check(await ha.value(f"switch.{p}_allow_charging") == "on", f"{tag}: switch on at once")
    check(await ha.value(f"sensor.{p}_car_status") == "charging", f"{tag}: charging again")

    title(f"{tag}: cable lock")
    for option, ust in (("locked", 2), ("automatic", 1), ("unlock_car_first", 0)):
        await setv(ha, f"select.{p}_cable_lock_mode", option)
        check((await sim(s, port))["ust"] == ust, f"{tag}: {option} -> ust {ust}")
        check(await ha.value(f"select.{p}_cable_lock_mode") == option, f"{tag}: select {option}")

    title(f"{tag}: charge limit")
    await sim(s, port, wh=1000)
    await setv(ha, f"number.{p}_charge_limit", 3.5)
    if api == "v1":
        check(not (await sim(s, port))["limit_active"], f"{tag}: limit alone does not stop (manual)")
        await setv(ha, f"select.{p}_stop_mode", "kwh_based")
    check((await sim(s, port))["limit_active"], f"{tag}: limit active on the charger")
    check(await ha.value(f"sensor.{p}_stop_mode") == "kWh based", f"{tag}: stop mode kWh based")
    check(await wait_value(ha, f"sensor.{p}_car_status", FINISHED, 60), f"{tag}: stopped at the limit")
    check(near(await num(ha, f"sensor.{p}_current_session_charged_energy"), 3.5, 0.02),
          f"{tag}: {await ha.value(f'sensor.{p}_current_session_charged_energy')} kWh charged")
    if api == "v1":
        await setv(ha, f"select.{p}_stop_mode", "manual")
    await setv(ha, f"number.{p}_charge_limit", 0)
    check(await ha.value(f"sensor.{p}_stop_mode") == "manual", f"{tag}: no limit: stop mode manual")
    check(await ha.value(f"sensor.{p}_car_status") == "charging", f"{tag}: charging again")

    title(f"{tag}: car unplugged / plugged in")
    await sim(s, port, plug=0)
    check(await wait_value(ha, f"sensor.{p}_car_status", "Charger ready, no vehicle"),
          f"{tag}: no vehicle")
    check(await num(ha, f"sensor.{p}_p_all") == 0, f"{tag}: power 0")
    await sim(s, port, plug=1)
    check(await wait_value(ha, f"sensor.{p}_car_status", "charging"),
          f"{tag}: charging after plugging in")

    title(f"{tag}: actions")
    calls = [
        ("set_max_current", {"max_current": 8}, "amp", 8),
        ("set_absolute_max_current", {"charger_absolute_max_current": 14}, "ama", 14),
        ("set_cable_lock_mode", {"cable_lock_mode": 1}, "ust", 1),
        ("set_charge_limit", {"charge_limit": 20}, "limit_wh", 20000),
    ]
    for service, data, key, expected in calls:
        status, _ = await ha.service("goecharger", service, {"charger_name": name, **data})
        check(status == 200 and (await sim(s, port))[key] == expected,
              f"{tag}: {service} -> {key} {expected}")
    check(await num(ha, f"number.{p}_max_current") == 8, f"{tag}: action shown at once")
    await ha.service("goecharger", "set_charge_limit", {"charger_name": name, "charge_limit": 0})
    await ha.service("goecharger", "set_absolute_max_current",
                     {"charger_name": name, "charger_absolute_max_current": 16})
    await ha.service("goecharger", "set_cable_lock_mode", {"charger_name": name, "cable_lock_mode": 0})

    title(f"{tag}: the charger refuses a setting")
    await sim(s, port, reject="amp,amx")
    status = await setv(ha, f"number.{p}_max_current", 9)
    check(status != 200, f"{tag}: error shown (HTTP {status})")
    check((await sim(s, port))["amp"] == 8, f"{tag}: charger keeps 8 A")
    check(await num(ha, f"number.{p}_max_current") == 8, f"{tag}: entity keeps 8 A")
    await sim(s, port, reject="")
    await setv(ha, f"number.{p}_max_current", 6)

    writes = (await sim(s, port))["writes"]
    check(all(w.startswith(f"{api} ") for w in writes), f"{tag}: all writes via API {api}")


async def v1_firmware_042(ha, s):
    """Firmware 042 (hardware v2) changes amx, not amp, when the current is set (#84)."""
    p, port, name = APIV1["p"], APIV1["port"], APIV1["name"]
    tag = f"{name} like firmware 042"
    await sim(s, port, plug=1, phases=3, reject="")
    await setv(ha, f"switch.{p}_allow_charging", "on")
    await setv(ha, f"number.{p}_max_current", 16)
    await sim(s, port, fw042=1)  # amp and amx 16, as in #84
    await refresh(ha, APIV1)

    title(f"{tag}: max current 16 A -> 10 A -> 16 A")
    for amps in (10, 16):
        check(await setv(ha, f"number.{p}_max_current", amps) == 200, f"{tag}: set {amps} A")
        state = await sim(s, port)
        check(state["amx"] == amps and state["amp"] == 16,
              f"{tag}: charger amx {state['amx']}, amp stays {state['amp']}")
        check(await num(ha, f"number.{p}_max_current") == amps, f"{tag}: number {amps} A")
        check(await num(ha, f"sensor.{p}_charger_max_current") == amps, f"{tag}: sensor {amps} A")
        check(await num(ha, f"sensor.{p}_i_l1") == amps, f"{tag}: car draws {amps} A")
    await sim(s, port, fw042=0)
    await setv(ha, f"number.{p}_max_current", 6)


async def max_of(ha, charger, key):
    state = await ha.state(f"number.{charger['p']}_{key}")
    return state["attributes"]["max"] if state else None


async def wait_max(ha, charger, key, expected, timeout=30):
    async def ok():
        return await max_of(ha, charger, key) == expected
    return await ha.wait(ok, timeout, 0.5, what=f"{key} max {expected}")


async def highest_current(ha, s):
    """11 kW (16 A) or 22 kW (32 A): reported with API v2, the setting with v1."""
    c, port = APIV2, APIV2["port"]
    e = await entry(ha, c)
    await reconfigure(ha, e["entry_id"], api_version="v2")
    await wait_api(ha, c, "v2")
    await options(ha, e["entry_id"], max_current_limit="16")
    await wait_loaded(ha, c)

    title("11 kW / 22 kW with API v2: reported by the charger")
    await sim(s, port, variant=22)
    check(await wait_max(ha, c, "absolute_max_current", 32), "22 kW: absolute max current up to 32 A (setting 16 A not used)")
    check(await setv(ha, f"number.{c['p']}_absolute_max_current", 20) == 200, "22 kW: 20 A accepted")
    check(await setv(ha, f"number.{c['p']}_max_current", 20) == 200, "22 kW: max current 20 A")
    check(await num(ha, f"sensor.{c['p']}_i_l1") == 20, "22 kW: car draws 20 A")
    check(await max_of(ha, c, "max_current") == 20, "max current at most the absolute max current (20 A)")
    await setv(ha, f"number.{c['p']}_absolute_max_current", 32)
    check(await max_of(ha, c, "max_current") == 20, "max current at most the cable (20 A)")
    await setv(ha, f"number.{c['p']}_max_current", 6)
    await setv(ha, f"number.{c['p']}_absolute_max_current", 16)
    await sim(s, port, variant=11)
    check(await wait_max(ha, c, "absolute_max_current", 16), "11 kW: absolute max current up to 16 A")
    check(await setv(ha, f"number.{c['p']}_absolute_max_current", 20) != 200, "11 kW: 20 A refused")
    await options(ha, e["entry_id"], max_current_limit="32")
    await wait_loaded(ha, c)
    check(await wait_max(ha, c, "absolute_max_current", 16), "11 kW with setting 32 A: still 16 A (charger wins)")

    title("11 kW / 22 kW with API v1: the setting")
    await sim(s, port, variant=22)
    await options(ha, e["entry_id"], max_current_limit="16")
    await wait_loaded(ha, c)
    await reconfigure(ha, e["entry_id"], api_version="v1")
    await wait_api(ha, c, "v1")
    check(await wait_max(ha, c, "absolute_max_current", 16), "setting 16 A: up to 16 A")
    check(await max_of(ha, c, "max_current") == 16, "setting 16 A: max current up to 16 A")
    check(await setv(ha, f"number.{c['p']}_absolute_max_current", 20) != 200, "setting 16 A: 20 A refused")
    check(await setv(ha, f"number.{c['p']}_max_current", 17) != 200, "setting 16 A: max current 17 A refused")
    check(await setv(ha, f"number.{c['p']}_max_current", 16) == 200, "setting 16 A: 16 A accepted")
    await options(ha, e["entry_id"], max_current_limit="32")
    await wait_loaded(ha, c)
    check(await wait_max(ha, c, "absolute_max_current", 32), "setting 32 A: up to 32 A")
    check(await setv(ha, f"number.{c['p']}_absolute_max_current", 20) == 200, "setting 32 A: 20 A accepted")
    check(await setv(ha, f"number.{c['p']}_max_current", 20) == 200, "setting 32 A: max current 20 A")
    check(await max_of(ha, c, "max_current") == 20, "max current at most the cable (20 A)")
    await setv(ha, f"number.{c['p']}_max_current", 6)
    await setv(ha, f"number.{c['p']}_absolute_max_current", 16)
    await options(ha, e["entry_id"], max_current_limit="16")
    await wait_loaded(ha, c)
    await sim(s, port, variant=11)
    d = await diagnostics(ha, e["entry_id"])
    check(d.get("variant_kw") is None, f"API v1: no variant reported ({d.get('variant_kw')})")
    await reconfigure(ha, e["entry_id"], api_version="v2")
    await wait_api(ha, c, "v2")


# --- steps ---------------------------------------------------------------

async def step_add(s):
    """Add and remove chargers with every API setting."""
    ha = HA(s, await HA.onboard(s))

    title("Add charger: form")
    _, r = await ha.post("/api/config/config_entries/flow", {"handler": "goecharger"})
    fields = {f["name"]: f for f in r["data_schema"]}
    check(list(fields) == ["host", "name", "scan_interval", "correction_factor",
                           "max_current_limit", "api_version"], f"fields {list(fields)}")
    check(fields["api_version"].get("default") == "auto", "API default: automatic")
    check(fields["api_version"]["selector"]["select"]["options"] == ["auto", "v1", "v2"],
          "API options auto, v1, v2")

    title("Add charger: errors")
    r = await add(ha, {"name": "x", "port": 8799}, "auto")
    check(r.get("errors") == {"base": "cannot_connect"}, f"no charger: {r.get('errors')}")
    r = await add(ha, APIV1, "v2")
    check(r.get("errors") == {"api_version": "api_not_supported"},
          f"{APIV1['name']} with API v2: {r.get('errors')}")

    for charger, api, expected in (
        (APIV1, "auto", "v1"), (APIV1, "v1", "v1"),
        (APIV2, "auto", "v2"), (APIV2, "v2", "v2"), (APIV2, "v1", "v1"),
    ):
        title(f"Add {charger['name']} with API {api}, then remove")
        r = await add(ha, charger, api)
        check(r.get("type") == "create_entry", f"created: {r.get('type')}")
        check(await wait_loaded(ha, charger), "loaded")
        check(await wait_api(ha, charger, expected, 30), f"uses API {expected}")
        e = await entry(ha, charger)
        check(e["title"] == charger["name"], "title is the name")
        names = await entities_of(ha, e["entry_id"])
        check(f"sensor.{charger['p']}_car_status" in names, f"entity IDs from the name ({len(names)})")
        check((f"select.{charger['p']}_stop_mode" in names) == (expected == "v1"),
              "stop mode select only with API v1")
        check(all((e in names) == (expected == "v2") for e in v2_entities(charger)),
              "restart, phase switching, force charging, charging reason only with API v2")
        check(len(await devices_of(ha, e["entry_id"])) == 1, "one device")
        check(await ha.value(f"sensor.{charger['p']}_car_status") == "charging", "charging")
        r = await add(ha, {**charger, "name": "other"}, api)
        check(r.get("reason") == "already_configured", f"same charger again: {r.get('reason')}")
        await remove(ha, charger)

    title("Add the chargers for the next steps")
    r = await add(ha, APIV1, "auto")
    check(r.get("type") == "create_entry", f"{APIV1['name']} automatic")
    r = await add(ha, {**APIV2, "port": APIV1["port"]}, "auto")
    check(r.get("errors") == {"name": "name_exists"} or r.get("reason") == "already_configured",
          f"same name or charger: {r.get('errors') or r.get('reason')}")
    r = await add(ha, APIV2, "v1")
    check(r.get("type") == "create_entry", f"{APIV2['name']} API v1 (made an old entry next)")


async def step_main(s):
    ha = HA(s, token())
    e1, e2 = await entry(ha, APIV1), await entry(ha, APIV2)

    title("Entry from before the API setting: repair")
    issues = await ha.issues()
    issue = issues.get(f"api_v2_available_{e2['entry_id']}")
    check(issue is not None and issue["severity"] == "warning" and issue["is_fixable"],
          f"{APIV2['name']}: fixable warning 'also has API v2'")
    check(not [i for i in issues if e1["entry_id"] in i], f"{APIV1['name']}: no repair")
    check(await api_of(ha, APIV2) == "v1", f"{APIV2['name']} still API v1")
    before = await entities_of(ha, e2["entry_id"])
    r = await fix(ha, f"api_v2_available_{e2['entry_id']}", "use_auto")
    check(r.get("_menu") == ["use_auto", "use_v1"], f"options {r.get('_menu')}")
    check(r.get("type") == "create_entry", "fixed: automatic")
    check(await wait_api(ha, APIV2, "v2"), f"{APIV2['name']} API v2")
    after = await entities_of(ha, e2["entry_id"])
    check(set(after) == (set(before) - {f"select.{APIV2['p']}_stop_mode"}) | set(v2_entities(APIV2)),
          "same entity IDs, stop mode select removed, entities of the API v2 added")
    check(f"api_v2_available_{e2['entry_id']}" not in await ha.issues(), "repair gone")
    check(await wait_value(ha, f"sensor.{APIV2['p']}_charger_temp", "18.88"), "v2: temperature")

    await charging(ha, s, APIV2, "v2")
    await v2_features(ha, s)

    title(f"Reconfigure {APIV2['name']}: API v1")
    current, r = await reconfigure(ha, e2["entry_id"], api_version="v1")
    check(current == {"host": "127.0.0.1:8702", "api_version": "auto"},
          f"form shows the address and the API: {current}")
    check(r.get("reason") == "reconfigure_successful", f"{r.get('reason')}")
    check(await wait_api(ha, APIV2, "v1"), "API v1")
    await wait_loaded(ha, APIV2)

    title(f"Options of {APIV2['name']}: 32 A, poll interval, correction factor")
    current, r = await options(ha, e2["entry_id"], max_current_limit="32", scan_interval=15,
                               correction_factor="1.5")
    check(current == {**{k: SETTINGS[k] for k in ("scan_interval", "correction_factor")},
                      "max_current_limit": SETTINGS["max_current_limit"]},
          f"form shows the settings of the setup: {current}")
    check(r.get("type") == "create_entry", f"options saved: {r.get('type')}")
    await wait_loaded(ha, APIV2)
    d = await diagnostics(ha, e2["entry_id"])
    check(d.get("coordinator", {}).get("update_interval") == "0:00:15",
          f"poll interval 15 s: {d.get('coordinator')}")

    async def corrected():
        total = await num(ha, f"sensor.{APIV2['p']}_energy_total")
        value = await num(ha, f"sensor.{APIV2['p']}_energy_total_corrected")
        return bool(total) and value is not None and near(value / total, 1.5, 0.001)
    check(await ha.wait(corrected, 30, 0.5, what="corrected x 1.5"), "corrected energy x 1.5")
    check(await wait_value(ha, f"select.{APIV2['p']}_stop_mode", "manual"), "stop mode select back")
    check(set(await entities_of(ha, e2["entry_id"])) == set(before),
          "same entity IDs as before (entities of the API v2 removed)")
    check(await model_of(ha, APIV2) == "HOME", "API v1: model HOME")
    state = await ha.state(f"number.{APIV2['p']}_absolute_max_current")
    check(state["attributes"]["max"] == 32, "absolute max current up to 32 A")
    e2 = await entry(ha, APIV2)
    current, r = await options(ha, e2["entry_id"], max_current_limit="16", scan_interval=10,
                               correction_factor="1.0")
    check(current["max_current_limit"] == "32" and current["scan_interval"] == 15,
          f"form shows the options: {current}")
    check(r.get("type") == "create_entry", "back to 16 A")
    await wait_loaded(ha, APIV2)

    await charging(ha, s, APIV2, "v1")
    await charging(ha, s, APIV1, "v1")
    await v1_firmware_042(ha, s)

    title("API v1 and v2 give the same values")
    await sim(s, APIV2["port"], plug=1, phases=3)
    await setv(ha, f"number.{APIV2['p']}_max_current", 10)
    keys = ["car_status", "charger_max_current", "charger_absolute_max_current", "charger_err",
            "charger_access", "stop_mode", "cable_lock_mode", "cable_max_current", "u_l1", "u_l2",
            "u_l3", "u_n", "i_l1", "i_l2", "i_l3", "p_l1", "p_l2", "p_l3", "p_all", "lf_l1",
            "lf_l2", "lf_l3", "pre_contactor_l1", "post_contactor_l1", "post_contactor_l3",
            "charge_limit", "adapter"]
    await wait_num(ha, f"sensor.{APIV2['p']}_i_l1", 10)
    v1 = await status_of(ha, APIV2)
    e2 = await entry(ha, APIV2)
    await reconfigure(ha, e2["entry_id"], api_version="v2")
    await wait_api(ha, APIV2, "v2")
    await wait_loaded(ha, APIV2)
    await wait_num(ha, f"sensor.{APIV2['p']}_i_l1", 10)
    v2 = await status_of(ha, APIV2)
    for k in keys:
        try:
            same = abs(float(v1.get(k)) - float(v2.get(k))) <= (0.06 if k.startswith("p_l") else 0.02)
        except (TypeError, ValueError):
            same = v1.get(k) == v2.get(k)
        check(same and v1.get(k) is not None, f"{k}: v1 {v1.get(k)} / v2 {v2.get(k)}")
    await setv(ha, f"number.{APIV2['p']}_max_current", 6)

    await highest_current(ha, s)

    title("Forced API v2 disabled in the go-e app")
    e2 = await entry(ha, APIV2)
    issue_id = f"api_not_available_{e2['entry_id']}"
    await sim(s, APIV2["port"], v2=0)
    check(await ha.wait(lambda: _has(ha, issue_id), 40, what="repair"), "repair 'API v2 does not answer'")
    issue = (await ha.issues()).get(issue_id, {})
    check(issue.get("severity") == "error", "repair is an error")
    check(issue.get("translation_placeholders", {}).get("other_api") == "v1", "suggests API v1")
    check(await ha.value(f"sensor.{APIV2['p']}_car_status") == "unavailable", "entities unavailable")
    r = await fix(ha, issue_id, "use_v1")
    check(r.get("_menu") == ["use_v1"] and r.get("type") == "create_entry", "fixed: use API v1")
    check(await wait_api(ha, APIV2, "v1"), "API v1")
    check(await wait_value(ha, f"sensor.{APIV2['p']}_car_status", "charging"), "available again")
    check(issue_id not in await ha.issues(), "repair gone")
    await sim(s, APIV2["port"], v2=1)

    title("Forced API v1 disabled in the go-e app, enabled again")
    await sim(s, APIV2["port"], v1=0)
    check(await ha.wait(lambda: _has(ha, issue_id), 40, what="repair"), "repair 'API v1 does not answer'")
    check((await ha.issues())[issue_id]["translation_placeholders"]["other_api"] == "v2", "suggests v2")
    await sim(s, APIV2["port"], v1=1)
    check(await ha.wait(lambda: _gone(ha, issue_id), 40, what="gone"), "repair disappears by itself")
    check(await wait_value(ha, f"sensor.{APIV2['p']}_car_status", "charging"), "available again")
    await sim(s, APIV2["port"], v1=0)
    await ha.wait(lambda: _has(ha, issue_id), 40, what="repair")
    r = await fix(ha, issue_id, "use_v2")
    check(r.get("type") == "create_entry", "fixed: use API v2")
    check(await wait_api(ha, APIV2, "v2"), "API v2")
    await sim(s, APIV2["port"], v1=1)

    title("Automatic: API v2 disabled -> API v1 without a repair")
    e2 = await entry(ha, APIV2)
    await reconfigure(ha, e2["entry_id"], api_version="auto")
    await wait_api(ha, APIV2, "v2")
    await sim(s, APIV2["port"], v2=0)
    check(await wait_api(ha, APIV2, "v1", 60), "switched to API v1 by itself")
    check(issue_id not in await ha.issues(), "no repair")
    await sim(s, APIV2["port"], v2=1)
    await reconfigure(ha, (await entry(ha, APIV2))["entry_id"], api_version="auto")
    await wait_api(ha, APIV2, "v2")

    title("Charger with API v1 only: API disabled -> no repair, unavailable")
    await sim(s, APIV1["port"], v1=0)
    check(await wait_value(ha, f"sensor.{APIV1['p']}_car_status", "unavailable", 40), "unavailable")
    check(not [i for i in await ha.issues() if e1["entry_id"] in i], "no repair (no other API)")
    await sim(s, APIV1["port"], v1=1)
    check(await wait_value(ha, f"sensor.{APIV1['p']}_car_status", "charging", 40), "available again")

    title("Charger offline while running")
    await sim(s, APIV2["port"], offline=1)
    check(await wait_value(ha, f"sensor.{APIV2['p']}_car_status", "unavailable", 40), "unavailable")
    check(not [i for i in await ha.issues() if "api_not_available" in i], "no API repair (offline)")
    await sim(s, APIV2["port"], offline=0)
    # Without e2e_helper: the poll of the integration finds the charger again
    check(await wait_value(ha, f"sensor.{APIV2['p']}_car_status", "charging", 40, refresh=False),
          "available again (next poll)")

    title("Display precision")
    for key, precision in (("u_l1", 2), ("u_n", 2), ("i_l1", 2), ("charger_max_current", 0),
                           ("charger_absolute_max_current", 0), ("cable_max_current", 0)):
        reg = await ha.registry(f"sensor.{APIV2['p']}_{key}") or {}
        got = (reg.get("options", {}).get("sensor") or {}).get("suggested_display_precision")
        check(got == precision, f"{key}: {got} decimals")

    title("Diagnostics without personal data")
    for charger in (APIV1, APIV2):
        d = await diagnostics(ha, (await entry(ha, charger))["entry_id"])
        leaks = [x for x in PRIVATE if x in json.dumps(d)]
        check("_status" not in d and not leaks, f"{charger['name']}: leaks {leaks}")


async def step_offline_start(s):
    """A charger offline when it is set up (like at the start of HA)."""
    ha = HA(s, token())
    title("Charger offline at the start")
    e2 = await entry(ha, APIV2)
    await sim(s, APIV2["port"], offline=1)
    await ha.post(f"/api/config/config_entries/entry/{e2['entry_id']}/reload")
    await asyncio.sleep(2)
    check((await entry(ha, APIV2))["state"] == "setup_retry", "entry waits for the charger")
    d = await diagnostics(ha, e2["entry_id"])
    check(d.get("entry_state") == "setup_retry", "diagnostics work and show the state")
    check("error" in d.get("fixture", {}), f"diagnostics show the error: {d.get('fixture')}")
    await sim(s, APIV2["port"], offline=0)
    check(await wait_loaded(ha, APIV2, 90), "set up by itself when the charger is back")


async def step_before_restart(s):
    ha = HA(s, token())
    snapshot = {}
    for charger in (APIV1, APIV2):
        e = await entry(ha, charger)
        snapshot[charger["name"]] = {
            "api": await api_of(ha, charger),
            "entities": await entities_of(ha, e["entry_id"]),
        }
    snapshot["issues"] = sorted(await ha.issues())
    SNAPSHOT.write_text(json.dumps(snapshot))
    print("snapshot saved")


async def step_after_restart(s):
    ha = HA(s, token())
    title("After a restart of Home Assistant")
    snapshot = json.loads(SNAPSHOT.read_text())
    for charger in (APIV1, APIV2):
        check(await wait_loaded(ha, charger, 60), f"{charger['name']}: loaded")
        check(await api_of(ha, charger) == snapshot[charger["name"]]["api"],
              f"{charger['name']}: same API {snapshot[charger['name']]['api']}")
        e = await entry(ha, charger)
        check(await entities_of(ha, e["entry_id"]) == snapshot[charger["name"]]["entities"],
              f"{charger['name']}: same entities")
        check(await wait_value(ha, f"sensor.{charger['p']}_car_status", "charging", refresh=False),
              f"{charger['name']}: charging")
    await asyncio.sleep(3)
    check(sorted(await ha.issues()) == snapshot["issues"], f"no new repairs: {sorted(await ha.issues())}")


async def step_remove(s):
    ha = HA(s, token())
    before = {}
    for charger in (APIV1, APIV2):
        title(f"Remove {charger['name']}")
        before[charger["name"]] = (await sim(s, charger["port"]))["requests"]
        await remove(ha, charger)
    # Longer than the poll interval (10 s), for both chargers at once
    await asyncio.sleep(12)
    for charger in (APIV1, APIV2):
        check((await sim(s, charger["port"]))["requests"] - before[charger["name"]] <= 2,
              f"{charger['name']}: no more requests to the charger")


async def discover(ha, charger, host="127.0.0.1", name="Garage"):
    """Announce a simulated charger as found in the network (mDNS)."""
    await ha.service("e2e_helper", "discover", {
        "host": host, "port": charger["port"], "serial": f"9{charger['port']}", "name": name})
    await asyncio.sleep(1)


async def found(ha):
    """Flows of chargers found in the network."""
    flows = await ha.call({"type": "config_entries/flow/progress"})
    return [f for f in flows if f["handler"] == "goecharger" and f["context"]["source"] == "zeroconf"]


async def host_of(ha, entry_id):
    """The address of a charger, as shown by "Reconfigure" (the flow is closed again)."""
    _, r = await ha.post("/api/config/config_entries/flow",
                         {"handler": "goecharger", "entry_id": entry_id})
    host = next(f["description"]["suggested_value"] for f in r["data_schema"] if f["name"] == "host")
    await ha.s.delete(f"http://127.0.0.1:8123/api/config/config_entries/flow/{r['flow_id']}",
                      headers=ha.h)
    return host


async def step_discovery(s):
    ha = HA(s, token())
    c = {**APIV2, "name": "go-e-found", "p": "goecharger_go_e_found"}

    title("Discovery: a charger is found in the network")
    await discover(ha, APIV2)
    flows = await found(ha)
    check(len(flows) == 1, f"offered once: {len(flows)}")
    check(flows and flows[0]["context"].get("title_placeholders") == {"name": "Garage"},
          "card shows the name from the go-e app")
    await discover(ha, APIV2)
    check(len(await found(ha)) == 1, "announced twice: still offered once")

    title("Discovery: add the found charger with a name")
    _, r = await ha.get(f"/api/config/config_entries/flow/{flows[0]['flow_id']}")
    check(r.get("step_id") == "zeroconf_confirm", f"form asks for the name: {r.get('step_id')}")
    check(r.get("description_placeholders", {}).get("host") == "127.0.0.1:8702",
          "form shows the address")
    _, r = await ha.post(f"/api/config/config_entries/flow/{flows[0]['flow_id']}",
                         {"name": c["name"]})
    check(r.get("type") == "create_entry", f"charger added: {r.get('type')}")
    check(await wait_loaded(ha, c), "loaded")
    check(await wait_api(ha, c, "v2"), "API automatic: v2")
    check(await ha.value(f"sensor.{c['p']}_car_status") not in (None, "unavailable"),
          "sensors available")
    check(await found(ha) == [], "no card left")
    await discover(ha, APIV2)
    check(await found(ha) == [], "set up: not offered again")

    title("Discovery: the charger has a new IP address")
    e = await entry(ha, c)
    await discover(ha, APIV2, host="127.0.0.2")

    async def moved():
        return await host_of(ha, e["entry_id"]) == "127.0.0.2:8702"
    check(await ha.wait(moved, 20, 1, what="new address"), "new address taken over")
    check(await wait_loaded(ha, c), "reloaded at the new address")
    before = (await sim(s, c["port"]))["requests"]
    await refresh(ha, c)
    check((await sim(s, c["port"]))["requests"] > before, "charger answers at the new address")
    await remove(ha, c)


async def _has(ha, issue_id):
    return issue_id in await ha.issues()


async def _gone(ha, issue_id):
    return issue_id not in await ha.issues()


async def power(ha, entity_id, value, unit="W"):
    """Set a power sensor (a state, like the sensor of another integration)."""
    await ha.post(f"/api/states/{entity_id}", {
        "state": str(value),
        "attributes": {"unit_of_measurement": unit, "device_class": "power"},
    })


async def pv_options(ha, entry_id, pv_data, modes=None, sensors=None):
    """Go through the options with PV data; return the results of the steps."""
    _, r = await ha.post("/api/config/config_entries/options/flow", {"handler": entry_id})
    url = f"/api/config/config_entries/options/flow/{r['flow_id']}"
    fields = [f["name"] for f in r["data_schema"]]
    current = {f["name"]: (f.get("description") or {}).get("suggested_value", f.get("default"))
               for f in r["data_schema"] if f["name"] != "pv_data"}
    results = {"init_fields": fields}
    _, r = await ha.post(url, {**current, "pv_data": pv_data})
    if r.get("step_id") != "pv_data":
        results["end"] = r
        return results
    _, r = await ha.post(url, modes)
    results["sensor_fields"] = [f["name"] for f in r.get("data_schema", [])]
    _, r = await ha.post(url, sensors)
    results["check"] = r
    if r.get("step_id") == "pv_data_check":
        # Saved on confirmation, also with the hint
        _, r = await ha.post(url, {})
    results["end"] = r
    return results


async def step_pv_data(s):
    """PV data from Home Assistant sensors (ids, beta) with the API v2."""
    ha = HA(s, token())
    port, p = APIV2["port"], APIV2["p"]
    e2 = (await entry(ha, APIV2))["entry_id"]
    title("PV data: not offered with the API v1")
    _, r = await reconfigure(ha, e2, api_version="v1")
    check(await wait_api(ha, APIV2, "v1"), "API v1")
    await wait_loaded(ha, APIV2)
    r = await pv_options(ha, e2, False)
    check("pv_data" not in r["init_fields"], f"no option with API v1: {r['init_fields']}")

    _, r = await reconfigure(ha, e2, api_version="v2")
    check(await wait_api(ha, APIV2, "v2"), "API v2")
    await wait_loaded(ha, APIV2)

    title("PV data: options (grid with two sensors, battery inverted)")
    await power(ha, "sensor.e2e_grid_import", 0)
    await power(ha, "sensor.e2e_grid_export", 1.2, "kW")
    await power(ha, "sensor.e2e_pv", 2500)
    await power(ha, "sensor.e2e_battery", 300)  # charging shown positive
    await power(ha, "sensor.e2e_off", "unavailable")
    sensors = {"grid_import": "sensor.e2e_grid_import", "grid_export": "sensor.e2e_grid_export",
               "pv_power": "sensor.e2e_pv", "battery_power": "sensor.e2e_off", "battery_invert": True}
    _, r = await ha.post("/api/config/config_entries/options/flow", {"handler": e2})
    url = f"/api/config/config_entries/options/flow/{r['flow_id']}"
    check("pv_data" in [f["name"] for f in r["data_schema"]], "option offered with API v2")
    current = {f["name"]: (f.get("description") or {}).get("suggested_value", f.get("default"))
               for f in r["data_schema"] if f["name"] != "pv_data"}
    _, r = await ha.post(url, {**current, "pv_data": True})
    check(r.get("step_id") == "pv_data", f"step modes: {r.get('step_id')}")
    _, r = await ha.post(url, {"grid_mode": "split", "battery_mode": "single"})
    fields = [f["name"] for f in r.get("data_schema", [])]
    check(fields == ["grid_import", "grid_export", "pv_power", "battery_power", "battery_invert"],
          f"sensor fields: {fields}")
    _, r = await ha.post(url, sensors)
    check(r.get("errors") == {"battery_power": "sensor_no_value"}, f"no value refused: {r.get('errors')}")
    _, r = await ha.post(url, {**sensors, "battery_power": "sensor.e2e_battery"})
    check(r.get("step_id") == "pv_data_check" and not r.get("errors"), f"check step: {r.get('errors')}")
    check(r.get("description_placeholders") == {"grid": "-1200", "pv": "2500", "battery": "-300",
                                                "house": "1000"},
          f"values as the charger gets them: {r.get('description_placeholders')}")
    _, r = await ha.post(url, {})
    check(r.get("type") == "create_entry", f"saved: {r.get('type')}")
    await wait_loaded(ha, APIV2)

    title("PV data: sent every 5 seconds")

    async def ids(expected):
        async def ok():
            return (await sim_state(s, port))["ids"] == expected
        return await ha.wait(ok, 15, 0.5, what=f"ids = {expected}", refresh=False)
    check(await ids({"pGrid": -1200.0, "pPv": 2500.0, "pAkku": -300.0}), "charger got the values")
    count = (await sim_state(s, port))["ids_count"]
    await asyncio.sleep(11)
    sent = (await sim_state(s, port))["ids_count"] - count
    check(2 <= sent <= 3, f"{sent} times in 11 s")
    await power(ha, "sensor.e2e_grid_export", 0, "kW")
    await power(ha, "sensor.e2e_grid_import", 800)
    check(await ids({"pGrid": 800.0, "pPv": 2500.0, "pAkku": -300.0}), "new grid value sent")
    check(await wait_num(ha, f"sensor.{p}_pv_data_grid", 800), "sensor: charger received 800 W")
    check(await num(ha, f"sensor.{p}_pv_data_battery") == -300, "sensor: battery -300 W")
    age = await num(ha, f"sensor.{p}_pv_data_age")
    check(age is not None and 0 <= age <= 10, f"sensor: age {age} s")
    check(((await ha.registry(f"sensor.{p}_pv_data_grid")) or {}).get("entity_category") == "diagnostic",
          "sensors are diagnostic")
    writes = (await diagnostics(ha, e2)).get("last_writes", [])
    check(not [w for w in writes if "pv_data" in w["call"]], "not in last_writes")

    title("PV data: grid sensor unavailable")
    await power(ha, "sensor.e2e_grid_import", "unavailable")

    async def problem():
        d = (await diagnostics(ha, e2)).get("pv_data") or {}
        return d.get("last_problem") == "no_grid_power"
    check(await ha.wait(problem, 10, 0.5, what="no_grid_power", refresh=False),
          "diagnostics: no grid power")
    check(await ids(None), "charger forgot the data after 10 s")
    check(await wait_value(ha, f"sensor.{p}_pv_data_grid", "unknown"), "sensor: unknown")
    await power(ha, "sensor.e2e_grid_import", 500)
    check(await ids({"pGrid": 500.0, "pPv": 2500.0, "pAkku": -300.0}), "sent again")
    d = (await diagnostics(ha, e2)).get("pv_data") or {}
    check(d.get("last_problem") is None and d.get("settings", {}).get("grid_mode") == "split",
          f"diagnostics: {d.get('last_problem')}, settings")
    check(d.get("last_sent") == {"grid": 500.0, "pv": 2500.0, "battery": -300.0},
          f"diagnostics: last sent {d.get('last_sent')}")

    title("PV data: one grid sensor in kW, wrong sign hinted")
    await power(ha, "sensor.e2e_grid", 2.0, "kW")  # from the grid, shown positive
    r = await pv_options(ha, e2, True, {"grid_mode": "single", "battery_mode": "none"},
                         {"grid_power": "sensor.e2e_grid", "grid_invert": True})
    check(r["sensor_fields"] == ["grid_power", "grid_invert", "pv_power"], f"fields {r['sensor_fields']}")
    hint = r.get("check") or {}
    check((hint.get("errors") or {}).get("base") == "check_signs"
          and hint.get("description_placeholders", {}).get("house") == "-2000",
          f"inverted by mistake: hint {hint.get('errors')}")
    check(r["end"].get("type") == "create_entry", "saved anyway")
    await wait_loaded(ha, APIV2)
    check(await ids({"pGrid": -2000.0}), "-2000 W sent, no PV, no battery")
    r = await pv_options(ha, e2, True, {"grid_mode": "single", "battery_mode": "none"},
                         {"grid_power": "sensor.e2e_grid", "grid_invert": False, "pv_power": "sensor.e2e_pv"})
    check(not (r.get("check") or {}).get("errors") and r["end"].get("type") == "create_entry",
          "not inverted: no hint")
    await wait_loaded(ha, APIV2)
    check(await ids({"pGrid": 2000.0, "pPv": 2500.0}), "2 kW sent as 2000 W")

    title("PV data: switched off")
    r = await pv_options(ha, e2, False)
    check(r["end"].get("type") == "create_entry", "saved")
    await wait_loaded(ha, APIV2)
    check(await ids(None), "nothing sent any more")
    check(await ha.registry(f"sensor.{p}_pv_data_grid") is None, "sensors removed")

    _, r = await reconfigure(ha, e2, api_version="v1")
    check(await wait_api(ha, APIV2, "v1"), "back to API v1")
    await wait_loaded(ha, APIV2)


STEPS = {"add": step_add, "main": step_main, "pv_data": step_pv_data, "offline_start": step_offline_start,
         "before_restart": step_before_restart, "after_restart": step_after_restart,
         "remove": step_remove, "discovery": step_discovery}

if __name__ == "__main__":
    run(STEPS[sys.argv[1]])
