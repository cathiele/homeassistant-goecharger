"""Simulated go-eCharger for end-to-end tests: one state, seen via API v1 and v2.

- Charging is accelerated (SPEED x real time), so a charge limit is reached
  within seconds. 1 or 3 phases; the car draws the set current, at most the
  absolute max current and the current of the cable.
- Charge limit like the real charger: API v1 dwo (0.1 kWh) + stp (2 = stop at
  limit); API v2 dwo (Wh, null = no limit). Both views share the limit.
- Allow charging: API v1 alw (0/1) <-> API v2 frc (1 = off, 0 = neutral).
- Current (API v1): amx (not written to flash) also changes amp, as
  firmware 60.x does. With fw042=1 like firmware 042 (hardware v2): amx is
  separate, amp stays; the charger charges with amx while it is above 0.
- Control (not part of the go-e API):
  GET /sim/state
  GET /sim/set?v1=0|1&v2=0|1&plug=0|1&phases=1|3&variant=11|22&wh=<Wh>
               &reject=<key,key>&offline=0|1&fw042=0|1
- Fake personal data (SSID, IP, card names, serial, cloud token) to check the
  anonymization of the diagnostics.

Usage: python sim.py PORT [v1only]
"""

import copy
import json
import sys
import time
from pathlib import Path
from urllib.parse import unquote

from aiohttp import web

# Recordings of the same charger with the API v1 and v2, taken at the same moment
FIXTURES = Path(__file__).parent
SPEED = 200.0  # simulated seconds per real second
VOLTAGE = 230.0
POWER_FACTOR = 95.0  # %
CABLE_MAX = 20
# Fake personal data of every simulated charger (plus its serial "9<port>")
PRIVATE = ["SIM-SSID", "Simulated-Garage", "Card-Alice", "10.9.8.7", "SIMTOKEN"]


class Charger:
    def __init__(self, serial: str, v2: bool) -> None:
        self.serial = serial
        self.v1_base = json.loads((FIXTURES / "fixture_v1.json").read_text())["status"]
        self.v2_base = json.loads((FIXTURES.parent / "tests/fixtures/v2/v4_fw60.6_charging.json").read_text())["status"]
        self.v1_enabled = True
        self.v2_enabled = v2  # an old charger has no API v2
        self.offline = False
        self.plugged = True
        self.phases = 3  # phases of the car (and of the automatic phase switching)
        self.psm = 0  # phase switching (API v2): 0 auto, 1 one phase, 2 three phases
        self.restarts = 0
        self.down_until = 0.0  # restarting (API v2 rst)
        self.variant = 11  # kW; only the API v2 reports it (var)
        self.amp = 6
        self.fw042 = False  # firmware 042: amx does not change amp
        self.amx = 0
        self.ama = 16
        self.frc = 0  # 0 neutral, 1 off, 2 on
        self.lmo = 3  # charging mode (API v2): 3 default, 4 eco, 5 Daily Trip
        self.awp = 3.0  # eco mode: highest price in ct/kWh
        self.fup = False  # eco mode: use PV surplus
        self.fst = 1400.0  # eco mode: PV surplus in W to start charging
        self.att = 21600  # Daily Trip: departure in seconds since midnight
        self.ate = 18000  # Daily Trip: energy in Wh
        self.ids: dict | None = None  # PV data (ids), kept for 10 s like the charger
        self.ids_at = 0.0  # real time when it was received (rbt runs faster, SPEED)
        self.ids_count = 0
        self.limit_wh = 18000.0  # stored charge limit
        self.limit_active = False
        self.ust = 0
        self.wh = 1000.0  # energy of the session
        self.eto = 7517268.0
        self.finished = False
        self.reject: set[str] = set()
        self.requests = 0
        self.last = time.monotonic()
        self.writes: list[str] = []
        self.uptime_ms = float(self.v2_base["rbt"])  # rbt
        self.charging_ms = 0.0  # duration of the current or last charging
        self.was_charging = False

    # --- physics ---
    def charging(self) -> bool:
        return self.plugged and self.frc != 1 and not self.finished

    def set_current(self) -> int:
        return self.amx if self.fw042 and self.amx else self.amp

    def current(self) -> float:
        return min(self.set_current(), self.ama, CABLE_MAX) if self.charging() else 0

    def active_phases(self) -> int:
        return {1: 1, 2: 3}.get(self.psm, self.phases)

    def phase_currents(self) -> list[float]:
        i = self.current()
        three = self.active_phases() == 3
        return [i, i if three else 0, i if three else 0]

    def phase_powers(self) -> list[float]:
        return [VOLTAGE * i * POWER_FACTOR / 100 for i in self.phase_currents()]

    def tick(self) -> None:
        now = time.monotonic()
        dt = (now - self.last) * SPEED
        self.last = now
        energy = sum(self.phase_powers()) * dt / 3600
        self.uptime_ms += dt * 1000
        if self.charging():
            # A new charging starts from 0
            self.charging_ms = (self.charging_ms if self.was_charging else 0) + dt * 1000
        self.was_charging = self.charging()
        if self.limit_active and self.charging() and self.wh + energy >= self.limit_wh:
            energy = max(self.limit_wh - self.wh, 0)
            self.finished = True
        self.wh += energy
        self.eto += energy

    def car(self) -> int:
        if not self.plugged:
            return 1
        return 2 if self.charging() else 4

    def pha(self) -> list[bool]:
        """Phases after (L1-L3) and before (L1-L3) the contactor."""
        return [i > 0 for i in self.phase_currents()] + [True, True, True]

    def pf(self) -> list[float]:
        return [POWER_FACTOR if i > 0 else 0 for i in self.phase_currents()] + [
            100 if self.charging() else 0
        ]

    # --- API v1 view ---
    def v1(self) -> dict:
        s = copy.deepcopy(self.v1_base)
        currents, powers = self.phase_currents(), self.phase_powers()
        s.update(
            car=str(self.car()), amp=str(self.amp), amx=str(self.amx if self.fw042 else self.amp), ama=str(self.ama),
            alw="0" if self.frc == 1 else "1", ust=str(self.ust), cbl=str(CABLE_MAX),
            stp="2" if self.limit_active else "0", dwo=str(round(self.limit_wh / 100)),
            dws=str(round(self.wh * 360)), eto=str(round(self.eto / 100)),
            pha=str(sum(1 << n for n, on in enumerate(self.pha()) if on)),
            sse=self.serial, wss="SIM-SSID", rna="Card-Alice",
        )
        s["nrg"] = [VOLTAGE, VOLTAGE, VOLTAGE, 1.23,
                    *(round(i * 10) for i in currents),
                    *(round(p / 100) for p in powers), 0, round(sum(powers) / 10),
                    *self.pf()]
        return s

    def v1_set(self, key: str, value: str) -> None:
        self.writes.append(f"v1 {key}={value}")
        if key in self.reject:
            return  # the charger keeps the old value
        if key == "amx" and self.fw042:
            self.amx = int(value)
        elif key in ("amp", "amx"):
            self.amp = int(value)
            self.amx = int(value)
        elif key == "ama":
            self.ama = int(value)
        elif key == "alw":
            self.frc = 0 if value == "1" else 1
        elif key == "ust":
            self.ust = int(value)
        elif key == "dwo":
            self.limit_wh = int(value) * 100
            self.finished = False
        elif key == "stp":
            self.limit_active = value == "2"
            self.finished = False

    def reason(self) -> int:
        """modelStatus: 3 forced on, 4 forced off, 6 charge limit, 15 default."""
        if self.frc == 2:
            return 3
        if self.frc == 1:
            return 4
        return 6 if self.finished else 15

    # --- API v2 view ---
    def v2(self) -> dict:
        s = copy.deepcopy(self.v2_base)
        currents, powers = self.phase_currents(), self.phase_powers()
        s.update(
            car=self.car(), amp=self.amp, ama=self.ama, frc=self.frc, alw=self.charging(),
            ust=self.ust, cbl=CABLE_MAX, dwo=self.limit_wh if self.limit_active else None,
            wh=self.wh, eto=self.eto, psm=self.psm, tma=[21.25, 16.5],
            modelStatus=self.reason(), pha=self.pha(), var=self.variant, lmo=self.lmo, awp=self.awp,
            fup=self.fup, fst=self.fst, att=self.att, ate=self.ate,
            pgrid=(self.pv_data() or {}).get("pGrid"), ppv=(self.pv_data() or {}).get("pPv"),
            pakku=(self.pv_data() or {}).get("pAkku"), dsrc="custom" if self.pv_data() else None,
            # rbt runs faster (SPEED): inva such that rbt - inva is the real age
            inva=(round(self.uptime_ms - (time.monotonic() - self.ids_at) * 1000)
                  if self.pv_data() else None),
            # No PV data: the energy of the session is "other"
            whs=0, whg=0, whb=0, who=self.wh,
            cus=3 if self.plugged else 1,  # locked while a car is connected
            rssi=-55, fhz=50.01,
            acu=self.current() if self.charging() else None, tpa=sum(powers), rbt=round(self.uptime_ms),
            cdi=({"type": 0, "value": round(self.uptime_ms - self.charging_ms)} if self.charging()
                 else {"type": 1, "value": round(self.charging_ms)}),
            sse=self.serial, mtp=f"go-eCharger/{self.serial}", fna="Simulated-Garage",
            data='{"url":"https://data.v3.go-e.io/data_ng?e=SIMTOKEN"}',
            ccw={"ssid": "SIM-SSID", "ip": "10.9.8.7"},
            wifis=[{"ssid": "SIM-SSID"}], cards=[{"name": "Card-Alice", "energy": 5, "cardId": True}],
            c0n="Card-Alice",
        )
        s["nrg"] = [VOLTAGE, VOLTAGE, VOLTAGE, 1.23, *currents, *powers, 0, sum(powers), *self.pf()]
        return s

    def pv_data(self) -> dict | None:
        """PV data that is not older than 10 s (the charger forgets it)."""
        if self.ids is None or time.monotonic() - self.ids_at > 10:
            return None
        return self.ids

    def v2_set(self, key: str, value):
        if key == "ids":
            # Every 5 s: counted, not added to writes
            if not isinstance(value, dict) or not isinstance(value.get("pGrid"), (int, float)):
                return "ids: tried to set api key with invalid json"
            self.ids, self.ids_at = value, time.monotonic()
            self.ids_count += 1
            return True
        self.writes.append(f"v2 {key}={json.dumps(value)}")
        if key in self.reject:
            return "rejected"
        if key == "amp":
            self.amp = int(value)
        elif key == "ama":
            self.ama = int(value)
        elif key == "frc":
            self.frc = int(value)
        elif key == "psm":
            self.psm = int(value)
        elif key == "fup":
            self.fup = bool(value)
        elif key == "fst":
            if float(value) < 0:
                return "value out of range"
            self.fst = float(value)
        elif key == "awp":
            self.awp = float(value)
        elif key == "att":
            if not 0 <= int(value) < 86400:
                return "value out of range"
            self.att = int(value)
        elif key == "ate":
            if int(value) < 0:
                return "value out of range"
            self.ate = int(value)
        elif key == "lmo":
            if int(value) not in (3, 4, 5):
                return "value out of range"
            self.lmo = int(value)
        elif key == "rst":
            self.restarts += 1
            self.down_until = time.monotonic() + 3
        elif key == "ust":
            self.ust = int(value)
        elif key == "dwo":
            self.limit_active = value is not None
            if value is not None:
                self.limit_wh = float(value)
            self.finished = False
        else:
            return "key not found or not writable"
        return True


def make_app(c: Charger) -> web.Application:
    def available(enabled: bool) -> None:
        c.requests += 1
        if c.offline or time.monotonic() < c.down_until:
            raise web.HTTPServiceUnavailable
        if not enabled:
            raise web.HTTPNotFound
        c.tick()

    async def v1_status(_r):
        available(c.v1_enabled)
        return web.json_response(c.v1())

    async def v1_set(r):
        available(c.v1_enabled)
        key, _, value = unquote(r.raw_path.split("?", 1)[1].removeprefix("payload=")).partition("=")
        c.v1_set(key, value)
        return web.json_response(c.v1())

    async def v2_status(r):
        available(c.v2_enabled)
        s = c.v2()
        if keys := r.query.get("filter"):
            s = {k: s[k] for k in keys.split(",") if k in s}
        return web.json_response(s)

    async def v2_set(r):
        available(c.v2_enabled)
        return web.json_response({k: c.v2_set(k, json.loads(v)) for k, v in r.query.items()})

    async def state(_r):
        c.tick()
        return web.json_response({
            "v1": c.v1_enabled, "v2": c.v2_enabled, "offline": c.offline, "car": c.car(),
            "plugged": c.plugged, "phases": c.phases, "amp": c.amp, "amx": c.amx, "ama": c.ama, "frc": c.frc,
            "limit_wh": c.limit_wh, "limit_active": c.limit_active, "wh": round(c.wh, 1),
            "ust": c.ust, "variant": c.variant, "psm": c.psm, "lmo": c.lmo, "awp": c.awp, "fup": c.fup, "fst": c.fst, "att": c.att, "ate": c.ate, "ids": c.pv_data(), "ids_count": c.ids_count, "restarts": c.restarts,
            "active_phases": c.active_phases(), "charging_s": round(c.charging_ms / 1000), "current": c.current(), "power_w": round(sum(c.phase_powers()), 1),
            "requests": c.requests, "writes": c.writes[-20:],
        })

    async def control(r):
        q = r.query
        for key in ("v1", "v2", "offline", "plug"):
            if key in q:
                setattr(c, {"v1": "v1_enabled", "v2": "v2_enabled", "plug": "plugged"}.get(key, key),
                        q[key] == "1")
        if "plug" in q:
            c.finished = False
        if "fw042" in q:
            c.fw042 = q["fw042"] == "1"
            c.amx = c.amp
        if "phases" in q:
            c.phases = int(q["phases"])
        if "psm" in q:
            c.psm = int(q["psm"])
        if "variant" in q:
            c.variant = int(q["variant"])
        if "wh" in q:
            c.wh = float(q["wh"])
        if "reject" in q:
            c.reject = {k for k in q["reject"].split(",") if k}
        return await state(r)

    app = web.Application()
    app.router.add_get("/status", v1_status)
    app.router.add_get("/mqtt", v1_set)
    app.router.add_get("/api/status", v2_status)
    app.router.add_get("/api/set", v2_set)
    app.router.add_get("/sim/state", state)
    app.router.add_get("/sim/set", control)
    return app


if __name__ == "__main__":
    port = int(sys.argv[1])
    charger = Charger(serial=f"9{port}", v2="v1only" not in sys.argv)
    # 127.0.0.2: the same charger at another address (discovery test)
    web.run_app(make_app(charger), host=["127.0.0.1", "127.0.0.2"], port=port, print=None)
